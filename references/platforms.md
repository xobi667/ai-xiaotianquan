# 平台和上游

基础检索只用 Python 标准库，尝试 GitHub、GitLab、Gitee、Codeberg、Hacker News、Reddit、skills.sh、npm、MCP 注册表等的公共接口。缺少站内接口或接口受限时查询指定域名的公开索引，并过滤站外结果。索引缺页时，AI 继续用自带搜索引擎或已授权站内会话去找。请求数量只代表检索范围。统一入口保留上游状态，返回候选后还要读原文。

| 上游 | 实际用途与启用方式 |
| --- | --- |
| [Tool Scout](https://github.com/LpcPaul/tool-scout-skill) | `setup tool-scout` 后可调用固定版本的 Python 检索器，限定 GitHub、npm、MCP、Open VSX 等公共入口 |
| [Union Search](https://github.com/runningZ1/union-search-skill) | `setup union-search` 准备独立虚拟环境。联合引擎使用免密钥 general 分组，将能取得的渠道状态一并保存 |
| [Vercel Skills](https://github.com/vercel-labs/skills) | 基础目录检索直连 skills.sh，`setup skills` 另提供固定版本的 `skills find`。用 `skill-link` 验证仓库中的具体技能文件 |
| [Agent Reach](https://github.com/Panniantong/Agent-Reach) | 检测已有程序或通过 `setup agent-reach` 准备入口，根据本机渠道配置搜索 GitHub 和 B 站。其他公开帖子可按上游 `channels` 列出的能力读取 |
| [OpenCLI](https://github.com/jackwener/OpenCLI) | 已有程序或 `setup opencli` 可搜 X 和知乎。`creators` 自动查询本机登记的只读站内搜索。核对的版本支持 `douyin search/detail`、`xiaohongshu search/note/comments` 和 B 站搜索。快手在该版本没有注册关键词适配器，转用普通浏览器。浏览器 Bridge 和平台登录按上游说明配置 |
| [web-access](https://github.com/eze-is/web-access) | `setup web-access` 准备上游技能文件。在 AI 中按其说明运行 `node scripts/check-deps.mjs` 核验浏览器，然后读取目标作品、评论或公开主页。作为交互式阅读入口 |
| [last30days](https://github.com/mvanhorn/last30days-skill) | `setup last30days` 后用 Python 3.12+ 调用原引擎。免费配置查 Hacker News 和 GitHub 近期讨论 |
| [last30days 中文版](https://github.com/Jesseovo/last30days-skill-cn) | `setup last30days-cn` 后查国内近期讨论，默认只调用免费入口。两个同名目录的上游独立存放 |
| [cross-platform-top50](https://github.com/siuserxiaowei/cross-platform-top50) | 采用覆盖记录、原文核验、转载合并和不足时按实际条目交付的方法 |
| [ECC 的 search-first](https://github.com/affaan-m/ECC/blob/main/skills/search-first/SKILL.md) | 实施前先查现有工程及可复用的包，决定采用、适配或自建 |
| [ReuseAtlas](https://github.com/goravgumber/reuse-atlas) | 把功能一项项对应到原仓库的文档、源码或接口，给出整合方法和缺口 |
| [Playwright](https://github.com/microsoft/playwright-python) | 中文作品站内关键词搜索和可见内容读取。支持临时浏览器或显式提供的本机 CDP 会话 |
| [MediaCrawler](https://github.com/NanmiCoder/MediaCrawler) | `import-posts` 读取已有 JSON/JSONL 的作品和评论导出。该上游声明非商业学习许可证，本仓库自行实现格式适配，运行实时检索用自有读取逻辑。[上游许可](https://github.com/NanmiCoder/MediaCrawler/blob/6b1f1693af27026be53044c6f091859c158e7c7b/LICENSE) |

完整上游地址、固定提交、许可证与环境条件记录在 [upstreams.json](upstreams.json)。`setup` 只准备点名的增强工具，搜索失败可以继续其他来源。部分上游需要首次平台登录或浏览器授权，工具存在只说明机器上找到了入口。
