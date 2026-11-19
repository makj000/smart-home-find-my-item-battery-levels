# Find My Battery Monitor Design

The daily launchd job runs `run.sh`, which executes `check_batteries.py`. The stable,
permission-bearing app exports Find My accessibility data; Python parses it, records one
reading per item per day, regenerates the report, and sends low-battery notifications.

每日 launchd 任务运行 `run.sh`，由它执行 `check_batteries.py`。具有稳定权限的应用导出 Find My 辅助功能数据；Python 负责解析、每天为每个物品记录一条读数、重新生成报告，并发送低电量通知。

## Microlog telemetry

Each run sends one sanitized outcome event directly to the Microlog REST API through
`microlog_client.py`. Successful events contain only duration, item count, low-item count,
report status, and alert status. Failed events contain only duration and exception class.
Item names, locations, exact battery levels, Find My text, exception messages, and report
contents never leave the machine.

每次运行都会通过 `microlog_client.py` 直接向 Microlog REST API 发送一条脱敏后的结果事件。成功事件只包含耗时、物品数量、低电量物品数量、报告状态和提醒状态；失败事件只包含耗时和异常类型。物品名称、位置、具体电量、Find My 原始文本、异常原文和报告内容绝不离开本机。

The client performs one synchronous `POST /logs/write` with a five-second timeout and no
retry. A telemetry failure is printed locally and never changes the battery job result. A
primary job failure is reported and then preserved as exit status 1.

客户端会同步执行一次 `POST /logs/write`，超时五秒且不重试。遥测失败只在本地打印，绝不会改变电池任务的结果。主任务失败时会上报异常类型，并继续保留退出码 1。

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
