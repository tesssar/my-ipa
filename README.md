# my-ipa

把 `tesssar` 在 GitHub 上 **star** 的、发布了 iOS IPA 的项目，自动汇总成一份 AltStore 格式的软件源（JSON），供 **LiveContainer** 的「源」页添加。

- 源地址：<https://tesssar.github.io/my-ipa/source.json>
- 网页预览：<https://tesssar.github.io/my-ipa/>
- 一键添加（LiveContainer 深链）：
  `livecontainer://source?url=https%3A%2F%2Ftesssar.github.io%2Fmy-ipa%2Fsource.json`

## 在 LiveContainer 里怎么用

1. 打开 LiveContainer → **源**（Sources）→ 右上角 **+** → 粘贴上面的源地址 → 确认。
2. 点开源，找到 App → **Install**，LiveContainer 会自动下载该版本 IPA 并安装。
3. **覆盖更新**：源页下拉/菜单点 **刷新** → 清单里 `metadata` 行显示的版本号变成新版本后，再点一次 **Install**；如果提示已存在相同 bundle id 的 App，选择覆盖已有的那个即可（应用数据保留）。

## 它是怎么工作的

`.github/workflows/update-source.yml` 每天 **北京时间 04:17**（UTC 20:17）跑一次，也可以在 Actions 页手动 `Run workflow`：

1. 列出 `github_user` 的 starred 仓库（每次运行 2 个 API 请求）。
2. 每个仓库看最近 `releases_per_page × max_release_pages` 个 release（默认最近 30 个），按发布时间倒序，取**最新一个带 `.ipa` 资产的 release**；预发布版本默认也收，在清单里会显示 `BETA` 徽标。
3. 对选中的 IPA **不整包下载**：用 HTTP Range 请求只读 zip 里的 `Payload/*.app/Info.plist`（拿到真实的应用名、bundle id、版本号、build 号、最低 iOS 版本）和包内自带的 `AppIcon*.png` 图标；读不到图标时回退到仓库作者头像。
4. 解析结果按 release asset id 缓存在 Actions cache 里，资产没变就直接复用，只有新发布的 IPA 才需要额外几次 Range 请求。
5. 生成 `dist/source.json`、`dist/icons/*`、`dist/index.html`，通过 `actions/deploy-pages` 发布到 GitHub Pages。产物不进 git 历史。

### 筛选规则

- 只认资产名以 `.ipa` 结尾的（`.tipa` 不收，`.ipa.sha256` 自然排除）。
- 名字里含 `debug` / `simulator` / `dsym` / `symbols` 的排除（`exclude_ipa_keywords` 可改）。
- 同一个 release 有多个 IPA 时，优先 `arm64`、`unsigned`，其次名字短的，最后按字母序，保证结果稳定。
- 不同仓库产出了相同 `bundleIdentifier` 时，只保留发布更晚的那一个。
- 一个 release 里同时有 apk / exe / zip / xz 等其他平台资产不影响筛选，只看 `.ipa`。

## 配置（`config.json`）

| 字段 | 说明 |
| --- | --- |
| `github_user` | 取哪个用户的 star 列表 |
| `source_name` / `source_identifier` | 源在 LiveContainer 里显示的名字 / 源标识 |
| `site_base_url` | GitHub Pages 地址（图标 URL、`sourceURL` 都基于它） |
| `repo_url` | 本仓库地址（显示用） |
| `include_prereleases` | 是否收录预发布版本，默认 `true` |
| `releases_per_page` / `max_release_pages` | 每个仓库最多看多少个 release，默认 30 × 1 |
| `exclude_repos` | 不想收录的仓库，如 `["owner/repo"]` |
| `extra_repos` | star 之外额外收录的仓库，如 `["owner/repo"]` |
| `exclude_ipa_keywords` | 排除的 IPA 文件名关键字 |
| `max_description_chars` | release 说明写进源的截断长度 |
| `max_ipa_bytes` | Range 读取失败时整包下载回退的大小上限 |

改完 `config.json` 后在 Actions 页手动跑一次即可生效。

## 本地调试

```bash
# 只测某几个仓库（不扫 star 列表）
ONLY_REPOS="owner/repo1,owner/repo2" python3 scripts/build_source.py
```

脚本只用 Python 标准库，产物写到 `dist/`，缓存在 `cache/`（都在 `.gitignore` 里）。不带 `GITHUB_TOKEN` 时走匿名 API（60 次/小时），全量扫描需要 token。

## 目录

```
scripts/build_source.py       生成脚本（纯标准库）
config.json                   配置
.github/workflows/update-source.yml  定时 + 手动触发，构建并部署 Pages
```
