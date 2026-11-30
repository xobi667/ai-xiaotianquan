# 命令与核验记录

所有命令从本 Skill 所在目录运行。用 `-o 文件名` 输出 UTF-8，省略时写到标准输出。平台失败和零结果会分别记录。

| 命令 | 用途 |
| --- | --- |
| `doctor` | 显示平台、已找到的工具入口和使用条件。站内登录和访问权限要在实际检索时确认 |
| `setup 工具名` | 在用户缓存按固定版本准备一个增强工具，重试复用同一版本。可用 `FIND_PROJECTS_CACHE` 改缓存位置 |
| `search 需求 --query 中文词 --query "English words"` | 搜代码站、包或社区，返回完整候选和逐渠道状态。按主题换词，再读原文 |
| `search 需求 --kind skill` | 优先检索 Skill 目录和仓库。可用 `--platforms github,skills` 指定平台，或 `--engines tool-scout` 指定已准备的引擎 |
| `skill-link vercel-labs/skills find-skills` | 读取上游文件并核对技能名，生成指向具体提交的文件链接 |
| `creators 关键词` | 默认在抖音、快手、小红书、B 站找作品，再追查仓库。每次每种入口打开的作品数量可用 `--limit` 调整 |
| `import-posts` | 关联已有 MediaCrawler 作品和评论的 JSON 数组或 JSONL，提取能追溯到作品的仓库线索 |
| `audit` | 按准确包版本或提交查公开恶意软件通告及漏洞。输出逐数据库状态、查询时间和通告链接 |
| `report review.json` | 把已经核实的候选排成 Markdown 榜单，可合并搜索和作品的原始记录 |

GitHub 常规搜索成功后，会用同一组功能词再查一遍 Star 少于 100 的仓库。两批结果合并，报告里可以看到来源。用户在关键词中明确指定 Star 范围时，沿用该范围。

## 从视频找到仓库

```console
python scripts/find_projects.py creators "开源 视频无损剪辑" --platforms douyin,kuaishou,xiaohongshu,bilibili --limit 3 -o works.json
python scripts/find_projects.py creators --url https://www.bilibili.com/video/BV1BU4y1q7ev/ --no-browser -o origin.json
python scripts/find_projects.py creators --url https://www.bilibili.com/video/BV1BU4y1q7ev/ --no-browser --captions my-transcript.vtt -o spoken.json
python scripts/find_projects.py import-posts --platform douyin --works contents.json --comments comments.jsonl -o imported.json
```

浏览器自动化优先使用已有 Playwright 和本机 Chromium、Edge 或 Chrome。需要时运行 `python scripts/find_projects.py setup playwright`。默认使用单独的临时浏览器。要复用已授权的登录会话，可在 `creators` 后传 `--cdp http://127.0.0.1:9222`，端口按你本机浏览器设置填写。平常用的 AI 已连着浏览器时，也可以照技能说明在页面中检索并查看评论。验证码、登录、页面只返回部分评论时，按实际覆盖报告。

`repo_mentions` 中的每条记录带作品链接和位置，如 `description`、`author_comment`、`pinned_comment`、`profile` 或 `subtitle`。字幕命中时附秒数。用 `name_leads` 里的名称配合作者和功能词搜索上游。`link_leads` 保留待核外链，`locator_hints` 保留「仓库名在置顶评论」之类的位置线索。`author_id` 取公开账号标识。平台没显示的数据保留为空。公开报告的作品链接会清理分享凭据。

## 核验具体版本并生成报告

```console
python scripts/find_projects.py audit --ecosystem PyPI --package moviepy --version 2.2.1 -o audit.json
python scripts/find_projects.py report review.json --search-results leads.json --creator-results origin.json -o report.md
```

也可以单独用 `audit --commit 完整提交SHA` 查 OSV。项目公开或没有查到通告，都不能证明运行它没有风险。把本次审计 JSON 放入候选的 `audits` 数组，并在候选中填写同一组 `ecosystem`、`package`、`version` 或同一 `commit`，生成榜单时会核对。检查来源可见 [GitHub Advisory Database](https://docs.github.com/en/rest/security-advisories/global-advisories) 和 [OSV](https://github.com/google/osv.dev/blob/master/docs/api/post-v1-query.md)。

下面是 `review.json` 的格式示例。示例使用文档级别，实际使用时换成这次打开的证据和数据。

```json
{
  "topic": "视频裁剪",
  "requirements": ["裁剪"],
  "projects": [{
    "name": "LosslessCut",
    "url": "https://github.com/mifi/lossless-cut",
    "features": {"裁剪": "https://github.com/mifi/lossless-cut#readme"},
    "level": "docs",
    "why": "已有电脑端界面可以划分并导出片段",
    "limitation": "需要把关键帧边界和输入格式纳入试验",
    "integration": "ready",
    "risk_note": "已定位作者维护的发布入口",
    "risk_evidence": "https://github.com/mifi/lossless-cut/releases"
  }]
}
```

`features` 的键对应本次 `requirements`，值是实际支持该功能的原始链接。`level` 取 `docs`、`source` 或 `tested`。实测填写 `test`，包括运行条件、操作和结果。其余可填 `version`、`commit`、`license`、`stars`、`updated`、`skill_url`、`niche_reason`、`audits`，日期采用 ISO 格式。接入程度 `integration` 取 `ready`、`adapt` 或 `reference`。镜像可附 `upstream_url` 与 `mirror_evidence`，有关系证据时才合并。确认恶意用 `risk: malicious`，有疑点待核用 `risk: hold`，并在 `risk_note` 给出原因。

手工核过的讨论放在 `posts`，包括 `platform`、`url`、`title`、`feedback` 和能看到的 `author`、`author_id`、`profile_url`、`followers`、`date`、`likes`、`votes`、`comments`。用 `--creator-results` 可多次传入作品记录。用 `--search-results` 合并同一主题的搜索覆盖，手工补查的平台放进 `coverage`，逐条写 `platform`、`route`、`status` 和受限原因。
