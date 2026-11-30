# ai-xiaotianquan

哮天犬-找项目

把这个仓库的链接和你的需求放在同一句话里。哮天犬会找开源项目、库和 Agent Skills，也会从中文博主分享的作品里找 GitHub 上不容易搜到的小项目。

> 使用 https://github.com/xobi667/ai-xiaotianquan 帮我找能裁剪、拼接视频并导出 MP4 的开源项目。看看有没有小博主分享过更好用的工具。

> 使用这个仓库找类似项目，把合适的组件接到我当前的工程，并实际验证视频能导出。

**给收到链接的 AI**　现在打开 [SKILL.md](./SKILL.md)，沿用用户刚说的需求开始检索。客户端只支持读一个页面时可直接打开[纯文本技能说明](https://raw.githubusercontent.com/xobi667/ai-xiaotianquan/main/SKILL.md)。能联网的聊天 AI 可以直接使用。在 Codex 等支持 Agent Skills 的客户端，可以安装一次，以后说 `$find-projects 帮我找……`。

## 一次搜索能拿到什么

| 你想知道的事 | 结果 |
| --- | --- |
| 哪个项目值得试 | 综合榜前 10 和其余合格项目，附功能证据、Star、最近更新、许可证、短板和风险核查 |
| 有没有小众好东西 | 按具体功能和使用场景找。低 Star 的项目可以凭源码、实测或用户记录进入主榜 |
| 博主到底分享了哪个仓库 | 从抖音、快手、小红书、B 站作品的简介、评论、主页和字幕追查，保留原作品、作者及公开 ID、可见互动数和线索位置 |
| 能否用在我的工程里 | 说明能直接用的库、需要改的部分和验证方法。明确要求实现时，在目标工程中接入并测试 |
| 到底查了哪里 | 列出实际检索渠道、受限页面、只有名称的线索以及没有读到的字段 |

## 本地使用

基础命令使用 Python 3.10 及以上。从仓库根目录运行。

```console
python scripts/find_projects.py doctor
python scripts/find_projects.py search "视频剪辑" --query "视频无损剪辑" --query "lossless video editor" -o leads.json
python scripts/find_projects.py creators "开源 无损剪辑 GitHub" --limit 2 -o creators.json
python scripts/find_projects.py creators --url https://www.bilibili.com/video/BV1BU4y1q7ev/ --no-browser
```

`search` 返回待核对的候选。AI 继续打开原文，用 `audit` 查具体版本的公开通告，最后生成榜单。`creators` 尝试公开检索入口，本机有 Playwright 时也会在站内按关键词搜索。平台要求登录时可以连接已授权浏览器。增强工具按需配置，免费公共来源先工作。[命令和榜单格式](references/commands.md) · [平台与工具接入](references/platforms.md) · [真实试用记录](examples/field-test.md)
