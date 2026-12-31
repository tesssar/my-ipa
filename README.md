# my-ipa

**English** | [简体中文](README.zh-CN.md)

Turns the iOS projects you **starred** on GitHub that ship IPA releases into a single AltStore-style source JSON for **LiveContainer** (Sources tab).

- **Source URL**: <https://tesssar.github.io/my-ipa/source.json>
- **Web preview**: <https://tesssar.github.io/my-ipa/>
- **Deep link**: `livecontainer://source?url=https%3A%2F%2Ftesssar.github.io%2Fmy-ipa%2Fsource.json`
- **Schedule**: every day at 12:00 Beijing time (UTC+8)

## Usage

1. Open **LiveContainer → Sources → +**, paste the source URL above, confirm.
   (Or open the web preview and tap the "add to LiveContainer" button.)
2. Expand the source to see the apps that currently have an IPA → tap **Install**; LiveContainer downloads and installs that version.
3. **Update an installed app**: once it ships a new release —
   - tap **Refresh** on the Sources page; the version shown in the list changes to the new one;
   - tap **Install** again. If LiveContainer notices an existing app with the same bundle identifier, choose to **overwrite it** — its data is kept.
4. Newly starred iOS projects need nothing from you: the next scheduled run adds them automatically, as long as their release contains a `.ipa`.
   To refresh immediately: repo **Actions** tab → pick "Update LiveContainer source" → **Run workflow**.

## What gets listed

- For each starred repo, the **newest release** among its 30 most recent releases that ships a `.ipa` asset. Prereleases are included and marked `BETA`.
- Only assets whose name ends with `.ipa` are considered (`.tipa` is not supported by LiveContainer and `.sha256` files are excluded automatically). Names containing `debug`, `simulator`, `dsym` or `symbols` are skipped; when a release ships several IPAs, `arm64` / `unsigned` ones win.
- App name, bundle identifier, version, build number, minimum iOS version and icon are read from the IPA's `Info.plist` / `AppIcon*.png` via HTTP Range requests — only a few KB from the zip are fetched, the IPA itself is never downloaded by the builder.
- The web preview lists everything that is currently in the source.

## Config (`config.json`)

| Field | Meaning |
| --- | --- |
| `github_user` | Whose starred repos to scan |
| `source_name` / `source_identifier` | Display name / identifier of the source |
| `site_base_url` / `repo_url` | Pages base URL / repository URL |
| `include_prereleases` | Include prereleases, default `true` |
| `releases_per_page` / `max_release_pages` | How many releases to look at per repo, default 30 |
| `exclude_repos` | Repos to skip, e.g. `["owner/repo"]` (e.g. `TrollInstallerX`, which is useless inside LiveContainer) |
| `extra_repos` | Repos to include even if not starred |
| `exclude_ipa_keywords` | Filename keywords that disqualify an IPA asset |
| `max_description_chars` / `max_ipa_bytes` | Release-note truncation length / cap for the full-download fallback |
| `download_proxy` | Optional prefix prepended to every IPA `downloadURL`, e.g. `"https://gh.monlor.com/"`; empty = direct GitHub links |

After editing, run the workflow manually once (editing `config.json` does not trigger it).

## Downloading via gh-proxy

If GitHub release downloads are slow or blocked on your phone, route the IPA links through a GitHub proxy. The proxy is baked into `downloadURL` when the source is built — LiveContainer itself needs no extra setting, just refresh the source after rebuilding.

- **Permanent**: set `"download_proxy"` to `"https://gh.monlor.com/"` on [line 15 of `config.json`](https://github.com/tesssar/my-ipa/blob/main/config.json#L15), then run the workflow manually once.
- **One-off / try another proxy**: Actions → "Update LiveContainer source" → **Run workflow** → fill the `download_proxy` input (overrides `config.json` for that run only; leave empty to use `config.json`).

A URL prefix turns `https://github.com/o/r/releases/download/t/a.ipa` into `<prefix>https://github.com/o/r/releases/download/t/a.ipa`.

Tested working (2026-12-31): `https://gh.monlor.com/`, `https://gh-proxy.com/`, `https://ghproxy.net/`, `https://gh-proxy.org/`. Mirrors come and go — if a download fails in LiveContainer, try another prefix or empty it.

## Schedule & keep-alive

- The schedule lives in `.github/workflows/update-source.yml` as `cron: "0 4 * * *"`. GitHub Actions cron is **UTC only**: `04:00 UTC = 12:00 Beijing time (UTC+8)`.
- GitHub disables scheduled workflows after 60 days without repository activity. Every run first executes `scripts/keepalive.py`: once `keepalive.json`'s `last_keepalive` is more than 30 days old it is bumped, committed and pushed, so the repository never goes quiet for 60 days.
- Only the daily schedule and manual `workflow_dispatch` trigger the workflow; the keep-alive commit does not re-trigger it.
- If it ever gets disabled anyway, GitHub emails you — re-enable it from the Actions tab or just run it manually.

## Local debugging

```bash
# Test only a few repos without scanning the star list
# (anonymous API allows 60 requests/hour; the full scan needs GITHUB_TOKEN)
ONLY_REPOS="owner/repo1,owner/repo2" python3 scripts/build_source.py

# Just report what the keep-alive script would do, change nothing
python3 scripts/keepalive.py --dry-run
```

Output goes to `dist/`, cache to `cache/` (both git-ignored).

## Layout

```
scripts/build_source.py              builds source.json / icons / index.html (stdlib only)
scripts/keepalive.py                 keep-alive: bumps keepalive.json and pushes when due
keepalive.json                       date of the last keep-alive bump
config.json                          configuration
.github/workflows/update-source.yml  daily schedule + manual dispatch, builds and deploys Pages
```
