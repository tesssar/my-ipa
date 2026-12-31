# my-ipa

[English](README.md) | **简体中文**

把你在 GitHub 上 **star** 的、发布了 iOS IPA 的项目，自动汇总成一份 AltStore 格式的软件源 JSON，供 **LiveContainer** 的「源 / Sources」页添加。

- **源地址**：<https://tesssar.github.io/my-ipa/source.json>
- **网页预览**：<https://tesssar.github.io/my-ipa/>
- **一键添加**：`livecontainer://source?url=https%3A%2F%2Ftesssar.github.io%2Fmy-ipa%2Fsource.json`
- **更新频率**：每天北京时间 12:00（UTC+8）自动更新

## 怎么用

1. 打开 LiveContainer → **源**（Sources）→ 右上角 **+** → 粘贴上面的源地址 → 确认。
   （或者打开网页预览，点“在 LiveContainer 中添加此源”按钮。）
2. 展开这个源，就能看到当前带 IPA 的 App 列表 → 点 **Install**，LiveContainer 会下载并安装该版本。
3. **覆盖更新已装的 App**：等它发了新版 →
   - 在源页点 **刷新**（或菜单里的 Refresh All），列表里的版本号会变成新版本；
   - 再点一次 **Install**；如果弹出相同 bundle id 的 App，选择**覆盖已有的那个**（应用数据保留）。
4. 之后 star 新的 iOS 项目不用做任何事，下一次定时任务会自动把它加进来（前提是它的 release 里带 `.ipa`）。
   想立刻更新：仓库 **Actions** 页 → 左侧选 "Update LiveContainer source" → **Run workflow**。

## 清单里会出现什么

- 每个 star 仓库看最近 30 个 release，取**最新一个带 `.ipa` 资产的 release**；预发布也会收，列表里会显示 `BETA`。
- 只认 `.ipa` 结尾的资产（LiveContainer 不支持 `.tipa`，`.sha256` 自动排除）；文件名含 `debug` / `simulator` / `dsym` / `symbols` 的排除；同一 release 有多个 IPA 时优先 `arm64`、`unsigned`。
- 应用名、bundle id、版本号、build 号、最低 iOS 版本、图标都从 IPA 的 `Info.plist` / `AppIcon*.png` 读出来（HTTP Range 只读 zip 里这几 KB，不整包下载）。
- 网页预览页列出的就是当前全部结果。

## 配置（`config.json`）

| 字段 | 说明 |
| --- | --- |
| `github_user` | 取哪个用户的 star 列表 |
| `source_name` / `source_identifier` | 源显示名 / 源标识 |
| `site_base_url` / `repo_url` | Pages 地址 / 仓库地址 |
| `include_prereleases` | 是否收录预发布，默认 `true` |
| `releases_per_page` / `max_release_pages` | 每个仓库最多看多少个 release，默认 30 个 |
| `exclude_repos` | 不想收录的仓库，如 `["owner/repo"]`（例如 `TrollInstallerX` 在 LiveContainer 里没用） |
| `extra_repos` | star 之外额外收录的仓库 |
| `exclude_ipa_keywords` | 排除的 IPA 文件名关键字 |
| `max_description_chars` / `max_ipa_bytes` | 说明截断长度 / 回退整包下载的上限 |
| `download_proxy` | 可选，拼在每个 IPA `downloadURL` 前面的前缀，如 `"https://gh.monlor.com/"`；留空则直连 GitHub |

改完 `config.json` 后在 Actions 页手动跑一次即可生效（改配置不会自动触发）。

## 通过 gh-proxy 加速下载

手机上直连 GitHub release 下载慢或被墙时，可以把 IPA 链接改走 GitHub 代理。代理前缀是在构建源时写进 `downloadURL` 的，LiveContainer 端不需要任何额外设置，重建后刷新源即可。

- **长期生效**：把 [`config.json` 第 15 行](https://github.com/tesssar/my-ipa/blob/main/config.json#L15) 的 `"download_proxy"` 改成 `"https://gh.monlor.com/"`，再到 Actions 页手动跑一次。
- **临时试别的代理**：Actions → “Update LiveContainer source” → **Run workflow** → 在 `download_proxy` 输入框里填前缀（只覆盖本次运行，留空则用 `config.json` 里的值）。

前缀会把 `https://github.com/o/r/releases/download/t/a.ipa` 变成 `<前缀>https://github.com/o/r/releases/download/t/a.ipa`。

2026-12-31 实测可用：`https://gh.monlor.com/`、`https://gh-proxy.com/`、`https://ghproxy.net/`、`https://gh-proxy.org/`。镜像站时好时坏，LiveContainer 里下载失败就换一个前缀或清空。

## 定时与保活

- 定时写在 `.github/workflows/update-source.yml` 的 `cron: "0 4 * * *"`。GitHub Actions 的 cron **只接受 UTC**，这里是换算后的值：`04:00 UTC = 12:00 北京时间`。改时间时按「北京时间 − 8 小时」换算。
- GitHub 会在仓库 **60 天没有任何活动**时自动停用定时任务。保活机制：每次运行先跑 `scripts/keepalive.py`，`keepalive.json` 里的 `last_keepalive` 超过 30 天就自动改成当天并 commit + push，让仓库始终保持活动、定时任务不会被停。
- 触发方式只有「每天定时」和「手动 Run workflow」，保活提交不会引起循环运行。
- 如果哪天真被停用了：GitHub 会发邮件，到 Actions 页点 **Enable workflow** 或手动 Run 一次即可恢复。

## 本地调试

```bash
# 只测某几个仓库（不扫 star 列表；匿名 API 60 次/小时，全量扫描需要 GITHUB_TOKEN）
ONLY_REPOS="owner/repo1,owner/repo2" python3 scripts/build_source.py

# 只看保活脚本会怎么判断，不改任何东西
python3 scripts/keepalive.py --dry-run
```

产物在 `dist/`，缓存在 `cache/`（都在 `.gitignore` 里，不进 git）。

## 目录

```
scripts/build_source.py              生成 source.json / icons / index.html（纯标准库）
scripts/keepalive.py                 保活：到期时 bump keepalive.json 并 push
keepalive.json                       最近一次保活日期
config.json                          配置
.github/workflows/update-source.yml  定时 + 手动触发，构建并部署 GitHub Pages
```
