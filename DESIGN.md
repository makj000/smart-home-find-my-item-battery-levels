# Battery Check Design

The daily launchd job `local.battery-level` (installed by `install-launch-agent.sh` from the project folder `~/dev/life/housework/battery-level`, which also removes the older labels `local.find-my-battery` and `com.kma.find-my-battery`) runs `run.sh`, which executes `check_batteries.py`. The stable,
permission-bearing app exports Find My accessibility data; Python parses it, records one
reading per item per day, regenerates the report, and sends low-battery notifications.

每日 launchd 任务 `local.battery-level`（由 `install-launch-agent.sh` 从项目文件夹 `~/dev/life/housework/battery-level` 安装，同时会移除旧的 `local.find-my-battery` 和 `com.kma.find-my-battery`）运行 `run.sh`，由它执行 `check_batteries.py`。具有稳定权限的应用导出 Find My 辅助功能数据；Python 负责解析、每天为每个物品记录一条读数、重新生成报告，并发送低电量通知。

The same run reads every Sonoff SNZB door sensor on the eWeLink account through its
device-list API (discovered by product model, so newly added sensors are picked up
automatically; the bridge is ignored), records their battery percentages in the same
SQLite history, and includes them in the report. A sensor at or below 20% or offline
triggers the existing Telegram channel.

Find My and eWeLink are read independently. If one source fails, its error (type and
message) is logged and sent to Telegram, the other source is still recorded, and the
report shows a red failure line for the failed source. The run fails with exit status 1
only when both sources fail; both failures are still recorded and the report regenerated first. The Find My read retries up to three times, waiting longer
each time, when the exporter finds no window, returns no or invalid JSON, or the list has no items
yet (a freshly launched Find My can be slow to load its list). When the exporter produces no output at all, it has crashed (stack overflow on a runaway Find My accessibility tree, seen 2026-12-04 and 2026-12-06), so the next attempt quits and relaunches Find My first.

同一次运行会通过 eWeLink 设备列表 API 读取账号下所有 Sonoff SNZB 门传感器（按产品型号自动发现，新增传感器会自动纳入，网桥会被忽略），将其电量百分比存入同一个 SQLite 历史库，并显示在报告中。传感器电量不高于 20% 或离线时，会通过现有 Telegram 渠道提醒。

Find My 和 eWeLink 两个数据源独立读取。任一数据源失败时，其错误（类型和原文）会记录到日志并发送到 Telegram，另一个数据源仍照常记录，报告中会为失败的数据源显示一行红色失败提示。只有两个数据源都失败时，任务才以退出码 1 失败；失败前仍会先记录两个失败并重新生成报告。当导出程序找不到窗口、没有返回 JSON 或 JSON 无效，或列表中还没有物品时（刚启动的 Find My 加载列表可能较慢），Find My 读取最多重试三次，每次等待更久。如果导出程序完全没有输出，说明它崩溃了（Find My 辅助功能树失控导致栈溢出，2026-12-04 和 2026-12-06 出现过），下一次尝试会先退出并重新打开 Find My。

## Reading the Find My window

The exporter opens Find My without activating it (and Python launches it with `open -g`), so the run never takes keyboard focus from the user's current app. It presses the Items tab itself, so a window left on People or
Devices still works. The exported elements list the map and any open item detail card
(which shows the item's street address) before the People/Devices/Items tabs, and the item
list after them. The parser therefore reads only the rows after the Items tab; a detail
card left open cannot add a fake item. If the Items tab is missing from the export, the
Find My read fails with an error instead of guessing; this is not retried, since it means
the window layout changed. The tab is matched with the same rule the exporter uses to press it.

导出程序打开 Find My 时不会激活它（Python 也用 `open -g` 启动），所以运行时不会抢走用户当前应用的键盘焦点。它会自己点击 Items 标签，所以即使窗口停在 People 或 Devices 页面也能正常工作。导出的元素先列出地图和任何打开着的物品详情卡片（其中包含物品的街道地址），然后是 People/Devices/Items 标签，最后才是物品列表。因此解析器只读取 Items 标签之后的行，打开着的详情卡片不会再产生假物品。如果导出中找不到 Items 标签，Find My 读取会报错，而不是猜测；这种错误不会重试，因为它意味着窗口布局变了。识别 Items 标签所用的规则与导出程序点击它时的规则相同。

## eWeLink credentials and cost

The eWeLink developer app ID and secret live in `~/.config/kma/ewelink.env` (mode 600),
shared with the Smart Home Dashboard and Door Latch projects. The one-time OAuth sign-in stores the access and refresh tokens in
`~/.config/kma/ewelink-oauth.json` with mode 600. The daily job refreshes the token
before expiry. Battery Check intends read-only use: it calls only the device-list API
and never a device-control API. The token's actual permission is set by eWeLink, not by
this project, and may allow controlling every device on the account, so treat the
token file as a control credential.

eWeLink 开发者应用 ID 和密钥保存在 `~/.config/kma/ewelink.env`（权限 600），与 Smart Home Dashboard 和 Door Latch 项目共用。一次性 OAuth 登录会将访问令牌和刷新令牌以 600 权限保存在 `~/.config/kma/ewelink-oauth.json`。每日任务会在令牌到期前刷新。Battery Check 的用意是只读：只调用设备列表 API，从不调用设备控制 API。但令牌的实际权限由 eWeLink 这个第三方决定，不由本项目决定，可能允许控制账号下的所有设备，因此应把令牌文件视为具有控制权限的凭据。

Each daily run makes one device-list request for all sensors; token refresh adds an
occasional request. Time grows with the number of returned devices, and SQLite keeps
one reading per sensor per day. At roughly 30 list requests per month, the expected
incremental charge is $0 under the eWeLink developer free allowance of 50,000 calls
per month; there is no new scheduler or AWS resource.

每天运行时会用一次设备列表请求读取所有传感器；偶尔刷新令牌会增加一次请求。耗时随返回的设备数量增长，SQLite 为每个传感器每天保留一条读数。每月约 30 次列表请求，处于 eWeLink 开发者每月 50,000 次的免费额度内，预计新增费用为 0 美元；不会新增调度器或 AWS 资源。

## Report contents

`battery_report.html` opens with a "Low Battery Now" table (items whose latest reading is at or below the threshold or says low battery; `spare` and `lost` items are left out), followed by the daily trend chart, the latest readings and the observations. Only items that were in the newest check appear anywhere in the report: an item that has left its source drops out of the report from the next check on, while its history stays in the database. The exception is a source that failed in the newest check: the items from that source's latest successful read stay in the report with their last reading, marked "stale, last read <date>", under a red failure line naming the source and error. The smart-home dashboard embeds this file.

`battery_report.html` 以"当前低电量"表开头（最新读数不高于阈值或提示低电量的物品；`spare` 和 `lost` 状态的物品不列入），随后是每日趋势图、最新读数和观察记录。只有出现在最新一次检查中的物品才会出现在报告里：已经从数据源中移除的物品，从下一次检查起就不再出现在报告中，其历史仍保留在数据库里。例外是在最新一次检查中读取失败的数据源：该数据源最近一次成功读取中出现的物品仍保留在报告中并显示最后一次读数，标注为"stale, last read <日期>"，上方有一行红色失败提示，写明数据源和错误。smart-home dashboard 会嵌入这个文件。

## History schema

Each reading row stores its `source` (`Find My` or `eWeLink`). The `source_failures` table
keeps one row per day per failed source with its error text; a successful rerun that day
removes it. The smart-home dashboard reads both from the pushed database so that its
counts match the report on a day a source fails.

每条读数都记录其 `source`（`Find My` 或 `eWeLink`）。`source_failures` 表为每个失败的数据源每天保存一行及其错误原文；当天重跑成功后会删除该行。smart-home dashboard 从推送过来的数据库读取这两项，使数据源失败当天的计数与报告一致。

## Microlog telemetry

Each run sends one sanitized outcome event directly to the Microlog REST API through
`microlog_client.py`. Successful events contain only duration, item count, low-item count,
report status, alert status, and per-source status (`find_my_status`, `sensor_status`); the
event is WARNING when an alert or either source failed. Failed events contain only duration and exception class.
Item names, locations, exact battery levels, Find My text, exception messages, and report
contents never leave the machine.

每次运行都会通过 `microlog_client.py` 直接向 Microlog REST API 发送一条脱敏后的结果事件。成功事件只包含耗时、物品数量、低电量物品数量、报告状态、提醒状态和各数据源状态（`find_my_status`、`sensor_status`），提醒或任一数据源失败时事件级别为 WARNING；失败事件只包含耗时和异常类型。物品名称、位置、具体电量、Find My 原始文本、异常原文和报告内容绝不离开本机。

The client performs one synchronous `POST /logs/write` with a five-second timeout and no
retry. A telemetry failure is printed locally and never changes the battery job result. A
primary job failure is reported and then preserved as exit status 1.

客户端会同步执行一次 `POST /logs/write`，超时五秒且不重试。遥测失败只在本地打印，绝不会改变电池任务的结果。主任务失败时会上报异常类型，并继续保留退出码 1。

Telegram alerts use the "Battery Level" bot: its token is `BATTERY_LEVEL_TELEGRAM_BOT_TOKEN`
in the ignored project `.env`, and the chat is always the global `KMA_TELEGRAM_CHAT_ID` from
`~/.config/kma/telegram.env`. A missing token or chat ID raises an error, which is logged,
instead of silently skipping the alert.

Telegram 提醒使用 "Battery Level" bot：其 token 是被忽略的项目 `.env` 中的 `BATTERY_LEVEL_TELEGRAM_BOT_TOKEN`，聊天始终使用 `~/.config/kma/telegram.env` 中的全局 `KMA_TELEGRAM_CHAT_ID`。缺少 token 或 chat ID 时会抛出错误并记录日志，而不是悄悄跳过提醒。

The job loads Telegram settings, then the gydd.com credential from
`~/.config/kma/microlog.env`, then the ignored project `.env`. Project values explicitly
override global values. This sends sanitized operational metadata to Microlog and does not
send Find My data or Telegram credentials.

任务会先加载 Telegram 配置，再从 `~/.config/kma/microlog.env` 加载 gydd.com 凭据，最后加载被忽略的项目 `.env`。项目值会明确覆盖全局值。这会把脱敏后的运行元数据发送到 Microlog，但不会发送 Find My 数据或 Telegram 凭据。

The repeated work is one sub-1-KB request per daily run, approximately 30 writes per month.
Time and data growth are `O(1)` per run; historical battery data is not uploaded. There is
no new scheduler or fixed cloud cost. Microlog usage cost depends on the gydd.com account
plan and must be checked after enabling the live credential.

重复工作是每天运行时发送一次小于 1 KB 的请求，约每月 30 次写入。每次运行的时间和数据增长均为 `O(1)`，不会上传历史电池数据。不会新增调度器或固定云成本。Microlog 使用成本取决于 gydd.com 账户套餐，启用有效凭据后必须核对。
