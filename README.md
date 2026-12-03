# Open-Tronics 的 Fork 目录

这是 [Open-Tronics](https://github.com/open-tronics) 的个人公开网站，用来浏览已经 fork 的仓库。目录以 [antmicro](https://github.com/antmicro) 的公开仓库为主，并另有按条目单独收录的其他上游。

**本站不是 antmicro 官方网站，也不代表 antmicro 或其他上游作者。** 站点外观和分类都是独立整理的，没有使用 antmicro 的品牌标识。

- 仓库：https://github.com/open-tronics/open-tronics.github.io
- 网站：https://open-tronics.github.io/

## 目录里有什么

- 授权公开清单里、已经成功 fork 或先前已存在的 **899** 个 antmicro 仓库。
- 另外按条目收录 **1** 个非 antmicro 仓库：[open-tronics/USB-LiDAR-VL53L9](https://github.com/open-tronics/USB-LiDAR-VL53L9)，上游是 [RemiFM/USB-LiDAR-VL53L9](https://github.com/RemiFM/USB-LiDAR-VL53L9)，分类为「传感器 / LiDAR」。
- 合计 **900** 个已 fork 仓库。这类额外条目只来自 `scripts/curated_extras.json`，重新生成时会保留；不会自动加入账号下的其他仓库。
- [caliptra-cov](https://github.com/antmicro/caliptra-cov) 和 [renode-udb](https://github.com/antmicro/renode-udb) 因为上游是空仓库，GitHub 不允许 fork，它们会单独列出，不会混进 900 个卡片里。
- 不会收录 open-tronics 账号下的私有仓库。
- 卡片同时给出「我的 Fork」和对应上游链接（例如「上游 antmicro」或「上游 RemiFM」），不会把非 antmicro 仓库标成 antmicro。
- 简介直接使用上游公开描述；没有简介时显示「暂无简介」，不会编造内容。
- 语言取自上游仓库的 GitHub 语言字段，并在页面上标明「上游语言」。本账号下的 fork 往往还没有语言统计，所以上游来源需要明确写出。

卡片采用个人板卡目录式布局：上方是封面图，下方是名称、分类、简介和链接。封面来自 `assets/covers/` 中的**站点自制分类插图**，按主分类选用，加载失败时回退到通用封面；这些插图不是官方板卡照片，也没有使用 antmicro 的品牌标识或官方门户资源。

页面提供搜索、主分类、次要标签、上游语言筛选、排序和分页。antmicro 仓库的分类先按仓库名（词边界，而不是随意子串）和上游简介 / 主题自动归类，再用 `scripts/classification_overrides.json` 做人工校正。单独收录的条目以 extras 文件里的分类为准。分类只供浏览，不是官方或最终结论；无法更具体判断的仓库会放在「开发工具与其他」。

## 如何重新生成数据

在仓库根目录运行：

```bash
python3 scripts/generate_catalog.py
python3 -m unittest discover -s tests -v
node tests/test_app.js
```

没有上面的本地快照时，依赖这些文件的目录不变量测试会跳过。登录名重写、分类单元测试，以及 `node tests/test_app.js` 对已提交 `data/catalog.json` 的检查仍会运行。

生成脚本默认读取这些本地文件，**不会**调用 GitHub API，也不会把密钥写进数据或日志：

- `/workspace/fork-handoff/grok-fork-handoff/manifest.json`
- `/workspace/fork-handoff/grok-fork-handoff/state.json`
- `/workspace/fork-handoff/grok-fork-handoff/results.csv`
- `/tmp/antmicro-repos.json`
- `/tmp/computerfanv1-repos.json`（文件名和里面的 `full_name` 可能仍是改名前的 `ComputerfanV1`。生成脚本只把它当作同一账号 id `97113402` 的历史快照来核对，写进目录的 fork 链接一律是 `https://github.com/open-tronics/...`。不要改这份快照。）
- `scripts/curated_extras.json`
- `scripts/classification_overrides.json`

可用参数改路径：`--manifest`、`--state`、`--results`、`--upstream`、`--owner`、`--overrides`、`--extras`、`--output`。加入 `--dry-run` 只打印分类计数，不写文件。

核验临时失败时，请仍然以 `state.json` 里 `created` 与 `already_exists` 的记录为准，不要用某一轮摘要里暂时偏低的 `verified` 数字过滤名单。

若要再收录个别非 antmicro 的已有公开 fork，把它写入 `scripts/curated_extras.json`，不要从账号仓库列表批量导入。

## 如何校正分类

编辑 `scripts/classification_overrides.json`，键必须是 antmicro 上游仓库的准确名称，例如：

```json
"rowhammer-tester": {
  "category": "tools",
  "tags": ["tools", "security", "dram"],
  "note": "Rowhammer 是 DRAM 干扰攻击测试，不是视频仓库。"
}
```

主分类必须是生成脚本里定义的 id 之一。单独收录条目的分类直接写在 extras 文件里。改完后重新运行生成脚本和测试。

## 本地预览

这是纯静态站点。不要用 `file://` 打开，否则浏览器可能无法读取 `data/catalog.json`。在仓库根目录运行：

```bash
python3 -m http.server 8080
```

然后访问 `http://127.0.0.1:8080/`。

GitHub Pages 从 `main` 分支根目录发布，仓库内有 `.nojekyll`，没有需要密钥的工作流，也没有自动定时刷新。

## 维护注意事项

- 不要把 token 写进源码、数据、日志或命令行。
- 不要改动已有的 fork 仓库，也不要改 fork 批次的状态、脚本或锁文件。
- 不要在未获明确要求时增加定时刷新或需要新密钥的 Actions。
- 独立域名可以以后再绑定。用户站点地址是 `https://open-tronics.github.io/`。GitHub Pages 用户站只在仓库名为 `open-tronics.github.io`、仓库公开并开启 Pages 之后才会提供该地址。
- 账号登录名是 `open-tronics`（显示名 Open-Tronics，用户 id `97113402`）。目录里的「我的 Fork」只接受 `https://github.com/open-tronics/...`。
