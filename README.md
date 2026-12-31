# my-ipa

把 `tesssar` 在 GitHub 上 **star** 的、发布了 iOS IPA 的项目，自动汇总成一份 AltStore 格式的软件源（JSON），供 **LiveContainer** 的「源 / Sources」页添加。

- **源地址 / Source URL**：<https://tesssar.github.io/my-ipa/source.json>
- **网页预览 / Web preview**：<https://tesssar.github.io/my-ipa/>
- **一键添加 / Deep link**：`livecontainer://source?url=https%3A%2F%2Ftesssar.github.io%2Fmy-ipa%2Fsource.json`
- **更新频率 / Schedule**：每天北京时间 12:00（UTC+8）自动更新

---

## 中文

### 怎么用

1. 打开 LiveContainer → **源**（Sources）→ 右上角 **+** → 粘贴上面的源地址 → 确认。
   （或者直接打开网页预览，点“在 LiveContainer 中添加此源”按钮。）
2. 展开这个源，就会看到当前带 IPA 的 App 列表 → 点 **Install**，LiveContainer 会下载并安装该版本。
3. **覆盖更新已装的 App**：等你装过的 App 发了新版 →
   - 在源页点 **刷新**（或菜单里的 Refresh All），列表里的版本号会变成新版本；
   - 再点一次 **Install**；如果弹出相同 bundle id 的 App，选择**覆盖已有的那个**（应用数据保留）。
4. 之后在 GitHub 上 **star 新的 iOS 项目不用做任何事**，下一次定时任务会自动把它加进来（前提是它的 release 里带 `.ipa`）。
   想立刻更新：仓库 **Actions** 页 → 左侧选 “Update LiveContainer source” → **Run workflow**。

### 清单里会出现什么

- 每个 star 仓库看最近 30 个 release，取**最新一个带 `.ipa` 资产的 release**；预发布也会收，列表里会显示 `BETA`。
- 只认 `.ipa` 结尾的资产（`.tipa` 不收，`.sha256` 自动排除）；文件名含 `debug` / `simulator` / `dsym` / `symbols` 的排除；同一 release 有多个 IPA 时优先 `arm64`、`unsigned`。
- 应用名、bundle id、版本号、build 号、最低 iOS 版本、图标都从 IPA 的 `Info.plist` / `AppIcon*.png` 读出来（HTTP Range 只读 zip 里这几 KB，不整包下载）。
- 想看全部 star 里谁有 IPA：网页预览页列出的就是当前全部结果。

### 怎么改配置（`config.json`）

| 字段 | 说明 |
| --- | --- |
| `github_user` | 取哪个用户的 star 列表 |
| `source_name` / `source_identifier` | 源显示名 / 源标识 |
| `site_base_url` / `repo_url` | Pages 地址 / 仓库地址 |
| `include_prereleases` | 是否收录预发布，默认 `true` |
| `releases_per_page` / `max_release_pages` | 每个仓库最多看多少个 release，默认 30 个 |
| `exclude_repos` | 不想收录的仓库，如 `["owner/repo"]`（例如 `TrollInstallerX` 这种在 LiveContainer 里没用的工具） |
| `extra_repos` | star 之外额外收录的仓库 |
| `exclude_ipa_keywords` | 排除的 IPA 文件名关键字 |
| `max_description_chars` / `max_ipa_bytes` | 说明截断长度 / 回退整包下载的上限 |

改完在 Actions 页手动 Run 一次即可生效（改 `config.json` 不会自动触发）。

### 定时与保活

- 定时写在 `.github/workflows/update-source.yml` 的 `cron: "0 4 * * *"`。GitHub Actions 的 cron **只接受 UTC**，这里是换算后的值：`04:00 UTC = 12:00 北京时间`。改时间时记得也按 UTC 换算（北京时间 − 8 小时）。
- GitHub 会在仓库 **60 天没有任何活动**时自动停用定时任务。保活机制：每次运行先跑 `scripts/keepalive.py`，`keepalive.json` 里的 `last_keepalive` 超过 30 天就自动改成当天并 commit + push，让仓库始终有活动、定时任务不会被停。
- 触发方式只有「每天定时」和「手动 Run workflow」，推送 `keepalive.json` 的 commit 不会引起循环运行。
- 如果哪天真被停用了：GitHub 会发邮件，到 Actions 页点 **Enable workflow** 或手动 Run 一次即可恢复。

### 本地调试

```bash
# 只测某几个仓库（不扫 star 列表；不带 token 走匿名 API 60 次/小时，全量扫描需要 token）
ONLY_REPOS="owner/repo1,owner/repo2" python3 scripts/build_source.py

# 看保活脚本判断（不改任何东西）
python3 scripts/keepalive.py --dry-run
```

产物在 `dist/`，缓存在 `cache/`（都在 `.gitignore` 里，不进 git）。

### 目录

```
scripts/build_source.py              生成 source.json / icons / index.html（纯标准库）
scripts/keepalive.py                 保活：定期 bump keepalive.json 并 push
keepalive.json                       最近一次保活日期
config.json                          配置
.github/workflows/update-source.yml  定时 + 手动触发，构建并部署 GitHub Pages
```

---

## English

### Usage

1. Open **LiveContainer → Sources → +**, paste `https://tesssar.github.io/my-ipa/source.json`, confirm.
   (Or open the web preview and tap the "add to LiveContainer" button.)
2. Expand the source, find an app, tap **Install** — LiveContainer downloads and installs that IPA.
3. **Update an installed app**: when its repo ships a new release, tap **Refresh** on the Sources page, then tap **Install** again. If LiveContainer asks about the existing app with the same bundle identifier, choose to overwrite it — its data is kept.
4. Starring new iOS projects on GitHub needs no action from you: the next scheduled run picks them up automatically as long as their releases ship a `.ipa`.
   To refresh right now: repo **Actions** tab → pick "Update LiveContainer source" → **Run workflow**.

### What gets listed

- For each starred repo, the latest release (out of the 30 most recent) that ships a `.ipa` asset. Prereleases are included and flagged `BETA`.
- Only assets whose name ends with `.ipa` (`.tipa` and `.sha256` are ignored). Names containing `debug`, `simulator`, `dsym` or `symbols` are skipped; when a release has several IPAs, `arm64` / `unsigned` ones win.
- App name, bundle id, version, build number, minimum iOS version and icon are read straight from the IPA's `Info.plist` / `AppIcon*.png` using HTTP Range requests — the IPA itself is never downloaded by the builder.

### Schedule & keep-alive

- The schedule lives in `.github/workflows/update-source.yml` as `cron: "0 4 * * *"`. GitHub Actions cron is **UTC only**: `04:00 UTC = 12:00 Beijing time (UTC+8)`.
- GitHub disables scheduled workflows after 60 days without repository activity. Every run first executes `scripts/keepalive.py`: once `keepalive.json`'s `last_keepalive` is older than 30 days it is bumped, committed and pushed, which keeps the repository active well inside the 60-day window.
- Only the daily schedule and manual `workflow_dispatch` trigger the workflow; the keep-alive commit does not re-trigger it.
- If it ever gets disabled anyway, GitHub emails you — re-enable it from the Actions tab.

### Config (`config.json`)

Key options: `github_user`, `include_prereleases`, `releases_per_page` / `max_release_pages`, `exclude_repos`, `extra_repos`, `exclude_ipa_keywords`. Run the workflow manually after editing.

### Local debugging

```bash
ONLY_REPOS="owner/repo1,owner/repo2" python3 scripts/build_source.py
python3 scripts/keepalive.py --dry-run
```

Output goes to `dist/`, cache to `cache/` (both git-ignored).
