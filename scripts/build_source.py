#!/usr/bin/env python3
"""Build an AltStore-style source JSON (read by LiveContainer's Sources tab).

What it does:
  1. Lists every repository starred by the configured GitHub user.
  2. For each repo, looks at its recent releases and picks the newest one that
     ships a `.ipa` asset (prereleases are optional).
  3. Reads only the IPA's `Info.plist` (and an icon if the IPA keeps a loose
     PNG) over HTTP Range requests, so the IPA itself is never downloaded.
  4. Writes `dist/source.json` + `dist/icons/*` and `dist/index.html`.

Only the Python standard library is used. Results of the IPA inspection are
cached in `cache/` (keyed by release asset id) so unchanged assets are not
fetched again on the next run.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import os
import plistlib
import re
import shutil
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

UA = "tesssar-star-ipa-source/1.0 (+https://github.com/tesssar/my-ipa)"
API = "https://api.github.com"
TZ_CN = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "cache"
DIST_DIR = ROOT / "dist"
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""

DEFAULTS = {
    "github_user": "tesssar",
    "source_name": "tesssar 的 Star IPA",
    "source_identifier": "io.github.tesssar.star-ipa-source",
    "site_base_url": "https://tesssar.github.io/my-ipa/",
    "repo_url": "https://github.com/tesssar/my-ipa",
    "include_prereleases": True,
    "releases_per_page": 30,
    "max_release_pages": 1,
    "exclude_repos": [],
    "extra_repos": [],
    "exclude_ipa_keywords": ["debug", "simulator", "dsym", "symbols"],
    "max_description_chars": 1200,
    "max_ipa_bytes": 600 * 1024 * 1024,
    # Optional prefix prepended to every IPA downloadURL, e.g.
    # "https://gh.monlor.com/" turns
    # https://github.com/o/r/releases/download/t/a.ipa into
    # https://gh.monlor.com/https://github.com/o/r/releases/download/t/a.ipa
    # Tested mirrors: gh.monlor.com, gh-proxy.com, ghproxy.net, gh-proxy.org
    "download_proxy": "",
}

TINTS = [
    "#2563EB", "#7C3AED", "#DB2777", "#DC2626", "#EA580C",
    "#16A34A", "#0D9488", "#0891B2", "#4F46E5", "#9333EA",
]


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- #
# HTTP helpers
# --------------------------------------------------------------------------- #

def _request(url, headers=None, timeout=45):
    req = Request(url, headers=headers or {})
    return urlopen(req, timeout=timeout)


def api_get(path: str, params=None):
    url = API + path
    if params:
        url += "?" + urlencode(params)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": UA,
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    last_err = None
    for attempt in range(4):
        try:
            with _request(url, headers) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            code = e.code
            hdrs = e.headers
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            e.close()
            last_err = RuntimeError(f"GET {url} -> HTTP {code}: {body}")
            if code == 404:
                raise last_err
            if code in (403, 429):
                remaining = hdrs.get("X-RateLimit-Remaining") if hdrs else None
                if remaining == "0":
                    raise RuntimeError(f"GitHub API rate limit exhausted ({url})")
                retry_after = hdrs.get("Retry-After") if hdrs else None
                if attempt < 2 and retry_after:
                    time.sleep(min(int(retry_after), 30))
                    continue
                if attempt < 2:
                    time.sleep(3 + attempt * 4)
                    continue
                raise last_err
            if code >= 500 and attempt < 2:
                time.sleep(2 + attempt * 4)
                continue
            raise last_err
        except (URLError, TimeoutError, ConnectionError, ValueError) as e:
            last_err = e
            if attempt < 2:
                time.sleep(2 + attempt * 4)
                continue
    raise last_err if isinstance(last_err, Exception) else RuntimeError("request failed")


# --------------------------------------------------------------------------- #
# Range-based remote zip reader
# --------------------------------------------------------------------------- #

def _range_get(url: str, start: int, end: int) -> bytes:
    headers = {
        "User-Agent": UA,
        "Range": f"bytes={start}-{end}",
        "Accept-Encoding": "identity",
    }
    last_err = None
    for attempt in range(3):
        try:
            with _request(url, headers) as resp:
                if resp.status != 206:
                    raise IOError(f"server did not honour Range (HTTP {resp.status})")
                return resp.read()
        except (HTTPError, URLError, TimeoutError, ConnectionError, OSError) as e:
            last_err = e
            if isinstance(e, HTTPError) and e.code in (404, 416):
                e.close()
                break
            time.sleep(1 + attempt)
    raise IOError(f"range request failed: {last_err}")


class RangeFile(io.RawIOBase):
    """Seekable read-only file backed by HTTP Range requests (for zipfile)."""

    def __init__(self, url: str):
        self.url = url
        self._pos = 0
        self._size = self._probe_size()

    def _probe_size(self) -> int:
        headers = {
            "User-Agent": UA,
            "Range": "bytes=0-0",
            "Accept-Encoding": "identity",
        }
        last_err = None
        for attempt in range(3):
            try:
                with _request(self.url, headers) as resp:
                    if resp.status != 206:
                        raise IOError(f"Range not supported (HTTP {resp.status})")
                    cr = resp.headers.get("Content-Range", "")
                    m = re.search(r"/(\d+)\s*$", cr)
                    if not m:
                        raise IOError(f"unexpected Content-Range: {cr!r}")
                    return int(m.group(1))
            except (HTTPError, URLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = e
                if isinstance(e, HTTPError):
                    e.close()
                time.sleep(1 + attempt)
        raise IOError(f"cannot determine IPA size: {last_err}")

    # io.RawIOBase plumbing
    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._pos

    def seek(self, offset, whence=io.SEEK_SET):
        if whence == io.SEEK_SET:
            pos = offset
        elif whence == io.SEEK_CUR:
            pos = self._pos + offset
        elif whence == io.SEEK_END:
            pos = self._size + offset
        else:
            raise ValueError(f"invalid whence: {whence}")
        if pos < 0:
            raise ValueError("negative seek position")
        self._pos = pos
        return pos

    def read(self, size=-1):
        if size is None or size < 0:
            size = self._size - self._pos
        if size <= 0 or self._pos >= self._size:
            return b""
        end = min(self._pos + size, self._size) - 1
        data = _range_get(self.url, self._pos, end)
        self._pos += len(data)
        return data


# --------------------------------------------------------------------------- #
# IPA inspection
# --------------------------------------------------------------------------- #

INFO_PLIST_RE = re.compile(r"^Payload/[^/]+\.app/Info\.plist$")
APP_PNG_RE = re.compile(r"^Payload/[^/]+\.app/([^/]+\.png)$", re.IGNORECASE)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _as_text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def parse_ipa(zf: zipfile.ZipFile):
    names = zf.namelist()

    info_name = next((n for n in names if INFO_PLIST_RE.match(n)), None)
    if not info_name:
        raise ValueError("no Payload/*.app/Info.plist inside IPA")
    info = plistlib.loads(zf.read(info_name))
    if not isinstance(info, dict):
        raise ValueError("Info.plist is not a dictionary")

    meta = {
        "name": _as_text(info.get("CFBundleDisplayName")) or _as_text(info.get("CFBundleName")),
        "bundle_id": _as_text(info.get("CFBundleIdentifier")),
        "version": _as_text(info.get("CFBundleShortVersionString")),
        "build": _as_text(info.get("CFBundleVersion")),
        "min_os": _as_text(info.get("MinimumOSVersion")),
    }

    # Loose PNG icons shipped next to the binary (newer apps keep icons only
    # in Assets.car, in which case we simply get None and fall back later).
    candidates = []
    for n in names:
        m = APP_PNG_RE.match(n)
        if not m:
            continue
        base = m.group(1).lower()
        if "appicon" in base:
            rank = 0
        elif base.startswith("icon"):
            rank = 1
        else:
            continue
        try:
            size = zf.getinfo(n).file_size
        except KeyError:
            continue
        candidates.append((rank, -size, n))
    candidates.sort()

    icon_bytes = None
    for _rank, _neg_size, n in candidates[:4]:
        try:
            data = zf.read(n)
        except Exception:
            continue
        if data.startswith(PNG_MAGIC) and len(data) <= 2 * 1024 * 1024:
            icon_bytes = data
            break
    return meta, icon_bytes


def _parse_full_download(url: str, cfg: dict):
    max_bytes = int(cfg["max_ipa_bytes"])
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "app.ipa"
        with _request(url, {"User-Agent": UA}) as resp, open(path, "wb") as f:
            total = 0
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise IOError("IPA larger than max_ipa_bytes, aborting fallback")
                f.write(chunk)
        with zipfile.ZipFile(path) as zf:
            return parse_ipa(zf)


def load_cache() -> dict:
    path = CACHE_DIR / "meta.json"
    try:
        data = json.loads(path.read_text("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("assets"), dict):
            return data
    except Exception:
        pass
    return {"version": 1, "assets": {}}


def save_cache(cache: dict) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / "meta.json").write_text(
        json.dumps(cache, ensure_ascii=False, indent=1, sort_keys=True), "utf-8"
    )


def inspect_asset(asset: dict, cache: dict, cfg: dict):
    """Return (entry_or_None, from_cache). entry = {fingerprint, meta, icon}."""
    aid = str(asset["id"])
    fingerprint = f"{asset.get('updated_at', '')}|{asset.get('size', '')}"
    cached = cache["assets"].get(aid)
    if cached and cached.get("fingerprint") == fingerprint:
        return cached, True

    url = asset["browser_download_url"]
    meta = None
    icon_bytes = None
    try:
        with zipfile.ZipFile(RangeFile(url)) as zf:
            meta, icon_bytes = parse_ipa(zf)
    except Exception as e:
        log(f"    range read failed ({e}); falling back to full download")
        try:
            meta, icon_bytes = _parse_full_download(url, cfg)
        except Exception as e2:
            log(f"    full download failed as well: {e2}")
            return None, False

    icon_rel = None
    if icon_bytes:
        icon_rel = f"icons/{aid}.png"
        (CACHE_DIR / "icons").mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / icon_rel).write_bytes(icon_bytes)

    entry = {"fingerprint": fingerprint, "asset_name": asset.get("name", ""), "meta": meta, "icon": icon_rel}
    cache["assets"][aid] = entry
    return entry, False


# --------------------------------------------------------------------------- #
# Release / asset selection
# --------------------------------------------------------------------------- #

def pick_ipa_asset(release: dict, exclude_keywords):
    candidates = []
    for asset in release.get("assets") or []:
        name = asset.get("name") or ""
        low = name.lower()
        if not low.endswith(".ipa"):
            continue
        if asset.get("state") not in (None, "uploaded"):
            continue
        if any(k in low for k in exclude_keywords):
            continue
        candidates.append(asset)
    if not candidates:
        return None

    def score(asset):
        low = asset["name"].lower()
        s = 0
        if "arm64" in low:
            s += 2
        if "unsigned" in low:
            s += 1
        if "trollstore" in low:
            s -= 2
        return s

    candidates.sort(key=lambda a: (-score(a), len(a["name"]), a["name"]))
    return candidates[0]


def list_releases(full_name: str, cfg: dict):
    per_page = int(cfg["releases_per_page"])
    releases = []
    for page in range(1, int(cfg["max_release_pages"]) + 1):
        batch = api_get(f"/repos/{full_name}/releases", {"per_page": per_page, "page": page})
        if not isinstance(batch, list) or not batch:
            break
        releases.extend(batch)
        if len(batch) < per_page:
            break
    releases = [r for r in releases if not r.get("draft")]
    releases.sort(key=lambda r: r.get("published_at") or r.get("created_at") or "", reverse=True)
    return releases


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "app"


def tint_for(key: str) -> str:
    digest = hashlib.md5(key.encode("utf-8")).hexdigest()
    return TINTS[int(digest[:8], 16) % len(TINTS)]


def iso_utc(published: str) -> str:
    dt = datetime.fromisoformat(published.replace("Z", "+00:00")).astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_app(repo: dict, release: dict, asset: dict, meta: dict | None, icon_file: str | None, cfg: dict):
    full_name = repo["full_name"]
    owner = (repo.get("owner") or {}).get("login") or full_name.split("/")[0]
    meta = meta or {}

    name = meta.get("name") or repo["name"]
    bundle_id = meta.get("bundle_id") or f"io.github.{slugify(owner)}.{slugify(repo['name'])}"
    tag = release.get("tag_name") or ""
    version = meta.get("version") or re.sub(r"^[vV]", "", tag) or "0"
    build = meta.get("build") or ""
    min_os = meta.get("min_os") or ""

    published = release.get("published_at") or release.get("created_at") or ""
    date_iso = iso_utc(published)
    date_cn = datetime.fromisoformat(published.replace("Z", "+00:00")).astimezone(TZ_CN).strftime("%Y-%m-%d")

    base = cfg["site_base_url"].rstrip("/") + "/"
    if icon_file:
        icon_url = base + "icons/" + icon_file
    else:
        icon_url = f"https://github.com/{owner}.png?size=200"

    body = (release.get("body") or "").strip()
    limit = int(cfg["max_description_chars"])
    if len(body) > limit:
        body = body[:limit].rstrip() + "\n…"
    description = body or f"来自 {full_name} 的 GitHub Release：{release.get('name') or tag}"

    download_url = asset["browser_download_url"]
    proxy = cfg.get("_proxy") or ""
    if proxy:
        download_url = proxy + download_url

    version_entry = {
        "version": version,
        "date": date_iso,
        "localizedDescription": (release.get("name") or f"{name} {tag}").strip()[:200],
        "downloadURL": download_url,
        "size": int(asset.get("size") or 0),
    }
    if build:
        version_entry["buildNumber"] = build
    if min_os:
        version_entry["minOSVersion"] = min_os

    app = {
        "name": name,
        "bundleIdentifier": bundle_id,
        "developerName": owner,
        "subtitle": f"更新于 {date_cn}",
        "localizedDescription": description,
        "iconURL": icon_url,
        "tintColor": tint_for(full_name),
        "beta": bool(release.get("prerelease")),
        "versions": [version_entry],
        "appPermissions": {"entitlements": [], "privacy": {}},
    }
    return app


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def load_config() -> dict:
    cfg = dict(DEFAULTS)
    path = ROOT / "config.json"
    if path.exists():
        user_cfg = json.loads(path.read_text("utf-8"))
        if isinstance(user_cfg, dict):
            cfg.update({k: v for k, v in user_cfg.items() if not k.startswith("_")})
    return cfg


def normalize_proxy(raw) -> str:
    """Return a usable downloadURL prefix (always ending with '/') or ''."""
    value = str(raw or "").strip()
    if not value:
        return ""
    if not re.match(r"^https?://\S+$", value):
        return ""
    return value.rstrip("/") + "/"


def write_index(apps, base: str, deep_link: str, cfg: dict, now_cn: datetime) -> None:
    rows = []
    for app in apps:
        v = app["versions"][0]
        badge = ' <span class="badge">BETA</span>' if app.get("beta") else ""
        rows.append(
            "<li><strong>{name}</strong>{badge}<br>"
            "<span class=\"meta\">{ver} &middot; {bid} &middot; {date}</span><br>"
            "<a href=\"{dl}\">IPA 下载</a></li>".format(
                name=html.escape(app["name"]),
                badge=badge,
                ver=html.escape(v["version"]),
                bid=html.escape(app["bundleIdentifier"]),
                date=html.escape(v["date"][:10]),
                dl=html.escape(v["downloadURL"], quote=True),
            )
        )
    page = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;max-width:720px;margin:32px auto;padding:0 16px;line-height:1.6;color:#111}}
code{{background:#f3f4f6;padding:2px 6px;border-radius:4px;word-break:break-all}}
a.btn{{display:inline-block;background:#2563eb;color:#fff;padding:10px 16px;border-radius:10px;text-decoration:none;margin:6px 8px 6px 0}}
.meta{{color:#6b7280;font-size:13px}}
.badge{{background:#f97316;color:#fff;font-size:11px;padding:1px 6px;border-radius:8px;vertical-align:middle}}
li{{margin-bottom:10px}}
</style></head><body>
<h1>{title}</h1>
<p>共 {count} 个应用 &middot; 生成于 {now} (UTC+8)</p>
<p><a class="btn" href="{deep}">在 LiveContainer 中添加此源</a></p>
<p>源地址：<br><code>{source}</code></p>
<p>项目：<a href="{repo}">{repo}</a></p>
<h2>应用</h2>
<ul>
{rows}
</ul>
</body></html>
""".format(
        title=html.escape(cfg["source_name"]),
        count=len(apps),
        now=now_cn.strftime("%Y-%m-%d %H:%M"),
        deep=html.escape(deep_link, quote=True),
        source=html.escape(base + "source.json"),
        repo=html.escape(cfg["repo_url"], quote=True),
        rows="\n".join(rows) or "<li>暂时没有带 IPA 的 star 项目。</li>",
    )
    (DIST_DIR / "index.html").write_text(page, "utf-8")


def main() -> int:
    cfg = load_config()
    env_proxy = (os.environ.get("DOWNLOAD_PROXY") or "").strip()
    if env_proxy:
        # A non-empty DOWNLOAD_PROXY (workflow_dispatch input) overrides config.json for this run.
        cfg["download_proxy"] = env_proxy
    raw_proxy = str(cfg.get("download_proxy") or "").strip()
    cfg["_proxy"] = normalize_proxy(raw_proxy)
    if cfg["_proxy"]:
        log(f"IPA downloadURL prefix: {cfg['_proxy']}")
    elif raw_proxy:
        log(f"ignoring invalid download_proxy {raw_proxy!r} (must start with http:// or https://)")
    else:
        log("IPA downloadURL: direct GitHub links (no proxy)")
    base = cfg["site_base_url"].rstrip("/") + "/"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (DIST_DIR / "icons").mkdir(parents=True, exist_ok=True)
    cache = load_cache()

    only = [s.strip() for s in os.environ.get("ONLY_REPOS", "").split(",") if s.strip()]
    if only:
        repos = [api_get(f"/repos/{name}") for name in only]
    else:
        repos = list_starred(cfg["github_user"])
        for name in cfg.get("extra_repos") or []:
            try:
                repos.append(api_get(f"/repos/{name}"))
            except Exception as e:
                log(f"extra repo {name} skipped: {e}")

    excluded = {x.lower() for x in (cfg.get("exclude_repos") or [])}
    seen = set()
    ordered = []
    for repo in repos:
        full_name = repo["full_name"]
        if full_name.lower() in excluded or full_name in seen:
            continue
        seen.add(full_name)
        ordered.append(repo)
    ordered.sort(key=lambda r: r["full_name"].lower())
    log(f"scanning {len(ordered)} repositories")

    apps = []
    used_asset_ids = set()
    icon_jobs = []  # (cache relative path, dist file name)
    keyword_list = [k.lower() for k in (cfg.get("exclude_ipa_keywords") or [])]

    for index, repo in enumerate(ordered, 1):
        full_name = repo["full_name"]
        try:
            chosen = None
            for release in list_releases(full_name, cfg):
                if release.get("prerelease") and not cfg["include_prereleases"]:
                    continue
                asset = pick_ipa_asset(release, keyword_list)
                if asset:
                    chosen = (release, asset)
                    break
            if not chosen:
                continue

            release, asset = chosen
            entry, from_cache = inspect_asset(asset, cache, cfg)
            meta = entry["meta"] if entry else None
            icon_file = None
            if entry and entry.get("icon"):
                icon_file = slugify(full_name) + ".png"
                icon_jobs.append((entry["icon"], icon_file, str(asset["id"])))
            app = build_app(repo, release, asset, meta, icon_file, cfg)
            apps.append(app)
            used_asset_ids.add(str(asset["id"]))
            extra = " (cached)" if from_cache else ""
            v = app["versions"][0]
            log(f"[{index}/{len(ordered)}] {full_name}: {app['name']} {v['version']} {app['bundleIdentifier']}{extra}{' [beta]' if app['beta'] else ''}")
        except Exception as e:
            log(f"[{index}/{len(ordered)}] {full_name}: skipped ({e})")

    # Sort newest first, de-duplicate by bundle id (keep the newest).
    apps.sort(key=lambda a: a["name"].lower())
    apps.sort(key=lambda a: a["versions"][0]["date"], reverse=True)
    deduped = []
    seen_bundles = set()
    for app in apps:
        bid = app["bundleIdentifier"]
        if bid in seen_bundles:
            log(f"duplicate bundle id {bid} from {app['developerName']}/{app['name']} skipped")
            continue
        seen_bundles.add(bid)
        deduped.append(app)
    apps = deduped

    # Copy icons into dist and drop stale files.
    wanted_icons = {name for _src, name, _aid in icon_jobs}
    for existing in (DIST_DIR / "icons").glob("*.png"):
        if existing.name not in wanted_icons:
            existing.unlink()
    for cache_rel, dist_name, asset_id in icon_jobs:
        src = CACHE_DIR / cache_rel
        if src.exists():
            shutil.copyfile(src, DIST_DIR / "icons" / dist_name)
        else:
            log(f"icon missing for asset {asset_id}")

    # Keep only cache entries still referenced by the output.
    cache["assets"] = {k: v for k, v in cache["assets"].items() if k in used_asset_ids}
    save_cache(cache)
    icon_dir = CACHE_DIR / "icons"
    if icon_dir.exists():
        for f in icon_dir.glob("*.png"):
            if f.stem not in used_asset_ids:
                f.unlink()

    now_cn = datetime.now(TZ_CN)
    source = {
        "name": cfg["source_name"],
        "identifier": cfg["source_identifier"],
        "sourceURL": base + "source.json",
        "subtitle": f"更新于 {now_cn:%Y-%m-%d %H:%M} (UTC+8) · {len(apps)} 个应用",
        "description": f"自动汇总 {cfg['github_user']} 在 GitHub 上 star 的项目里最新的 iOS IPA 发布，含未签名包；由 GitHub Actions 定时生成。",
        "website": cfg["repo_url"],
        "tintColor": "#2563EB",
        "featuredApps": [a["bundleIdentifier"] for a in apps],
        "apps": apps,
        "news": [],
    }
    (DIST_DIR / "source.json").write_text(
        json.dumps(source, ensure_ascii=False, indent=2) + "\n", "utf-8"
    )

    deep_link = "livecontainer://source?url=" + quote(base + "source.json", safe="")
    write_index(apps, base, deep_link, cfg, now_cn)
    log(f"done: {len(apps)} app(s) -> {DIST_DIR / 'source.json'}")
    return 0


def list_starred(user: str):
    repos = []
    page = 1
    while page <= 20:
        batch = api_get(f"/users/{user}/starred", {"per_page": 100, "page": page})
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


if __name__ == "__main__":
    sys.exit(main())
