# 体彩云端全域工作台

[工作台](https://2914504629-cloud.github.io/llllll/index.html) · [足球](https://2914504629-cloud.github.io/llllll/football.html) · [篮球](https://2914504629-cloud.github.io/llllll/basketball.html) · [实时数据](https://2914504629-cloud.github.io/llllll/daily_live_feed.json) · [运行日志](https://github.com/2914504629-cloud/llllll/actions/workflows/cloud_24x7_autopilot.yml)

## 手机上手

安卓在 Chrome 菜单中选「添加到主屏幕」或「安装应用」。iPhone 在 Safari 的分享菜单中选「添加到主屏幕」。三个入口分别有自己的安装清单。

先看页面的官方赔率提示和票根来源。日期按北京时间计算，左右滑动或点箭头换日期，日历可补拉指定日的赛程。球队行显示实际开球日，周几编号按体彩销售日筛选。标记「未配号」「仅赛程」的场次没有有效官方盘，供看比分和分析。标记「参考」的编号、赔率、单关标志来自随工程提供的历史样本，须核对官方在售数据。

点击右上角「工具与设置」可切换报单与量化视图、导航中英文、音效及自动轮询。可在「数据工具箱」粘贴同一行的一场赔率，例如 `周六301 客胜1.54 主胜2.06 让分+3.5 大小214.5`。足球用 `周六022 主胜3.20 平3.25 客胜1.90`。每条数据单独一行，粘贴后核对匹配的球队、时间和玩法。

选择票根后打开「合并报单」。独立分打逐单调整金额。合并过关按球种拆分，以组内第一场的金额为整张串票的金额。没有单关资格的孤立场次不应单独出票。展示的兑付为按输入赔率相乘得到的理论值，不包含停售、限额、税费等调整。模型的胜率、历史结果和对冲演算都不保证收益。

## 个人账本

账本与个人留单留在当前浏览器，清除网站数据会清除未备份记录。已开赛或无价格的比赛不会生成新赛前票根。待开奖记录保留至完场，跨日更新不删单。个人账本只有在打开网页时才会同步比分、补做个人复盘。关机期间运行的公开工作流仅处理公共数据、公共推荐及其赛果。

1. 在 [GitHub Gist](https://gist.github.com/) 新建 Secret Gist，文件名为 `bkt_v40_cloud_vault.json`，初始内容为 `{}`。复制网址末尾的 Gist ID。
2. 在 [GitHub 令牌设置](https://github.com/settings/tokens) 创建仅有 `gist` 权限的 classic token，设置有效期。在「工具与设置 → 数据工具箱」填写 ID 和令牌，点「推送上云」。
3. 另一台设备填相同 ID，点「拉取云端包」。同一笔记录以拉取版本为准，已结算留单优先于待开奖。推送会整体替换远端文件，多台设备交替使用时先拉后改。建议操作前在「风控」页导出 JSON 备份。
4. Secret Gist [持有链接即可阅读](https://docs.github.com/en/get-started/writing-on-github/editing-and-sharing-content-with-gists/creating-gists)。不要保存实名、支付资料或凭据。令牌和推送配置仅保留于浏览器会话，导出文件不包含这些字段。

## 云端运行

仓库为 `2914504629-cloud/llllll`，发布源为 `main:/docs`。工作流 `cloud_24x7_autopilot.yml` 使用 GitHub 托管的 Ubuntu 和 Python 3.11，按 UTC 的 `7,27,47 * * * *` 计划触发。每次运行执行规则测试、拉取赛事、更新经验库与 JSON、提交变更并请求重建 Pages。无需本地服务，不使用模型 API。[GitHub 定时任务可能延迟或在高负载时跳过](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)。本项目不承诺精确的 20 分钟更新间隔。

- ESPN 覆盖 NBA、英超、西甲、德甲、意甲、法甲的赛程、比分和新闻，NBA 另查伤情。只使用明确标记为完场的比分。足球仅认常规全场，篮球含加时。篮球分差达到 22 分采用 0.35 倍学习率。按赛事 ID 去重。保留原仓库篮球经验与工程的足球基线，来源完整的新增比赛才进入自动学习。
- 每次先访问 `webapi.sporttery.cn`，按足球、篮球分别判断。遇到 HTTP 567、空响应、没有有效未来盘口时，再并行读取 500彩票网和彩票宝的公开竞彩混合过关页。下一次仍先查官方。第三方 SP 只供核对，实际销售与出票以体彩为准。
- 在「竞彩赔率」可看到来源、抓取时间和逐场报价。时间为云端抓取时间，不能据此判断上游最后调价的时刻。Actions 计划每小时第 7、27、47 分钟全量巡航，第 17、37、57 分钟补查赔率。两类任务都可能排队。网页每 60 秒读取最新快照，超过 60 分钟的快照暂停用于自动留单。无需开机或本机进程。
- 补查时若最近 5 分钟已有正常快照且无新开赛或截止，跳过重复请求。发现盘口、场次、来源状态变化或距上次更新满 20 分钟时执行一次完整同步。其余情况沿用原文件，不改时间戳。手动启动工作流默认全量同步，勾选 `check_odds` 可单独验证补查。
- `sources.football`、`sources.basketball` 表示最终取数状态。`oddsSources` 记录两条官方接口和备用源各自状态、场数与冲突数。原有的 `sportteryFootball`、`sportteryBasketball` 数组继续供三个入口读取。每场记录 `quoteSource`、`saleYmd`、`matchYmd`、`saleEnd`、`fetchedAt`、`expiresAt`，可交叉核对的场次另有 `verifiedBy` 和 `verifiedPools`。同场来源的截止时间不同时取较早的一个。停售的赛前数据只供复盘，冲突标为待核对。缺少真实赔率、单关标志或确认比分时不能用模型值替代。全部来源不可用时失败退出，保留上次文件。
- 浏览器前台打开时每 60 秒读取 `./daily_live_feed.json` 和公开 ESPN 数据。移动系统可能暂停后台标签。service worker 只缓存本项目的静态外壳，实时 JSON、Gist 和推送请求均不走静态缓存。
- 浏览器直接读取 ESPN 受限时，使用 GitHub 同源赛程档案。默认覆盖上月、当月和未来两个月的每日更新，已有历史档案保留。近期实时源优先于月度档案。未收录的月份可在 Actions 手动运行时填入 `calendar_month`，例如 `202510`。有效范围取决于 ESPN 已发布的赛程。
- 四类玩法分别校准。默认入选线为 4.5%。连错两次或至少三笔样本高估超过 8 个百分点时收紧至 6%，置信度乘 0.94。连错三次或至少五笔样本高估超过 15 个百分点时收紧至 8.5%，置信度乘 0.90。手动重置不会删除历史留单。
- 若需要关机后的锁屏推送，用 `gh secret set NTFY_TOPIC -R 2914504629-cloud/llllll` 交互式录入，也可把名称换成 `PUSHPLUS_TOKEN` 或 `BARK_KEY`。网页中「手机与推送」仅供会话内试发，不能修改仓库 Secrets。不要把值粘贴到源代码。

## 再次部署

安装 Git 和 GitHub CLI 后，在已授权的 PowerShell 中进入解压后的项目根目录执行下方命令。需要对该仓库和工作流有写权限。若使用便携 gh，可在命令后追加 `-GhPath 'gh.exe 的完整路径'`。

```powershell
.\deploy.ps1
```

脚本在临时目录检出最新 main，覆盖工程文件，保留远端当前的两份动态数据，移除旧版同用途工作流并正常推送。然后触发巡航。不会强制覆盖分支或配置后台程序。日常运行无需再次执行。仅手动刷新可使用 `gh workflow run cloud_24x7_autopilot.yml -R 2914504629-cloud/llllll --ref main`。
