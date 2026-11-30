# 真实试用记录

采集日期为 2026 年 12 月 1 日（北京时间）。互动量是当时页面或公开接口的读数。项目和博主可以继续更新。

## 从博主的作品找到仓库

| 平台与作品 | 发布者与公开 ID | 粉丝 | 点赞 | 评论 | 追查结果 |
| --- | --- | ---: | ---: | ---: | --- |
| [抖音 · 一句话能做出完整视频？](https://www.douyin.com/video/7665341822520151342) | [灵姐说AI](https://www.douyin.com/user/MS4wLjABAAAARYxb8w5iCjQyvM_l0eZs4_yfs9q1MCnietIjTdG50jk)，作品 ID `7665341822520151342` | 6,238 | 7 | 1 | 从作品正文提取到 `calesthio/OpenMontage`，GitHub 将它指向现维护仓库 [OpenMontageInc/OpenMontage](https://github.com/OpenMontageInc/OpenMontage) |
| [B 站 · 如何无损切割截取视频片段](https://www.bilibili.com/video/BV1BU4y1q7ev/) | [秋日暖阳Brian生活志](https://space.bilibili.com/327222212)，UID `327222212` | 3,761 | 997 | 157 | 作品简介直接给出 [LosslessCut 发布页](https://github.com/mifi/lossless-cut/releases)。同时读到了作者主页和公开评论样本，未取得公开字幕轨 |
| [抖音 · 我开源了 Codex 剪辑 Skill](https://www.douyin.com/video/7665205045093366950) | [Codex普通人实验室](https://www.douyin.com/user/MS4wLjABAAAAj-cai65OjsyMzTNhWl0ITqotNqyBHTKJiEPrg97-FzI)，作品 ID `7665205045093366950` | 页面显示 3.8 万 | 1,239 | 94 | 作者说仓库名在置顶评论。本次可见评论没有给出可核实的仓库名，保留为待核实线索 |
| [B 站 · 一缕阳光bi 的作品](https://www.bilibili.com/video/BV1Sc1szmEMp/) | [一缕阳光bi](https://space.bilibili.com/518555953)，UID `518555953` | 27 | 3 | 0 | 用项目名在 B 站关键词搜索找到。2026 年 11 月 27 日发布的作品简介直接给出 [LosslessCut](https://github.com/mifi/lossless-cut) |

前两条有仓库地址的作品来自功能关键词和公开索引，再逐条回到原作品获取数据。另用「LosslessCut 无损剪辑」做四平台站内测试，B 站返回了含项目链接的[另一条作品](https://www.bilibili.com/video/BV1GiicB5ENP/)。抖音关键词页返回验证码，小红书提示网络访问受限，快手返回平台错误。能读单条作品和能浏览站内搜索结果，分别记录。

同样用 `video trimmer` 查 GitHub，常规入口的前三项各有 492、1,180、779 个 Star。再查小项目时找到了 [deepandroid/video-trimmer](https://github.com/deepandroid/video-trimmer)（39 Star）、[freddyfang/android-video-trimmer](https://github.com/freddyfang/android-video-trimmer)（61 Star）和 [maykbrito/yt-trimmer](https://github.com/maykbrito/yt-trimmer)（80 Star）。这三项作为候选，仍需按目标工程核对功能和维护情况。

## 用哮天犬找采集工具

用「MediaCrawler」和「抖音 爬虫」在 GitHub、GitLab、Gitee 和中文内容站检索，这次拿到 11 条去重线索。又实际运行了 Tool Scout 验证检索通路。核对后选择了 [MediaCrawler 的数据模型](https://github.com/NanmiCoder/MediaCrawler/blob/6b1f1693af27026be53044c6f091859c158e7c7b/database/models.py)做作品与评论导入兼容。实时查找使用 [Playwright](https://github.com/microsoft/playwright-python) 读取正常网页和平台提供的公开内容。评论按作品 ID 关联，字幕命中保留秒数。

## 找 Skill 与接入项目

- 在一个全新 AI 会话里，只给本地仓库首页和「找一个能按任务发现 Agent Skills 的 Skill」的需求。查询返回 36 条去重线索，打开作者的 [find-skills 技能文件](https://github.com/vercel-labs/skills/blob/281623211e5a315d8c60dc08bf5cd911c1d8fd46/skills/find-skills/SKILL.md)核对名称。在临时目录用 `skills@1.9.1` 查 `pdf --owner anthropics`，命中并读到 [Anthropic 的 PDF Skill](https://github.com/anthropics/skills/blob/e4bb5d960d87126ff3b3a8af1a104b7db67560ba/skills/pdf/SKILL.md)。
- 发布后另开一个全新 AI 会话，只给公开仓库链接和「找无损视频剪辑项目，附一条 B 站原帖」的需求。它用网页检索找到原示例之外的[录屏奇侠教程](https://www.bilibili.com/video/BV1B34y1V77e/)，再用本 Skill 读作品。作者 UID 为 `321660668`，采集时有 1,006 赞、161 条评论，简介直接链接 LosslessCut。随后用 `creators "LosslessCut" --platforms bilibili --limit 3` 在站内找到了同一作品和上表中 27 位粉丝的作者。[作品公开数据](https://api.bilibili.com/x/web-interface/view?bvid=BV1B34y1V77e)
- 用中英文关键词查视频剪辑得到 67 条待核线索。为验证「找完结合去做」，在单独的临时 Python 工程接入本机 [FFmpeg](https://ffmpeg.org/ffmpeg-filters.html)，由命令行入口裁剪两段样片并拼接。导出的 H.264 MP4 为 2.000 秒、40 帧。完整解码后确认第 15 帧为红色、第 16 帧为蓝色，符合裁剪与拼接边界。
- 对具体包版本同时查 OSV、GitHub 普通通告和恶意软件通告。另用一条已公开的恶意软件通告实测版本匹配，结果为 `malicious`。回归测试验证这种版本进不了推荐榜。[通告记录](https://github.com/advisories/GHSA-qr3w-xq4p-6575)
