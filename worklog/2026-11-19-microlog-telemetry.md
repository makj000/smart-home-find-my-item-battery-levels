# Microlog Telemetry Integration — 2026-11-19

# Microlog 遥测接入 — 2026-11-19

Kejia approved direct Microlog REST API integration for Pickleball, Achieve3000, and Find My battery monitoring, using the gydd.com Microlog account and no MCP calls.

Kejia 批准为 Pickleball、Achieve3000 和 Find My 电池监控直接接入 Microlog REST API，使用 gydd.com Microlog 账户，不使用 MCP call。

The daily battery job now reports one sanitized completion or failure event. Only aggregate counts, status tokens, duration, and exception class are eligible; item names, locations, exact levels, Find My text, reports, and exception text remain local. Existing uncommitted item-status work was preserved.

每日电池任务现在会上报一条脱敏后的完成或失败事件。只允许发送汇总数量、状态标记、耗时和异常类型；物品名称、位置、具体电量、Find My 原始文本、报告和异常原文保留在本地。现有未提交的物品状态改动已保留。

Unit tests pass. After Kejia refreshed and re-enabled the gydd.com API key, a sanitized integration-test event was accepted by Microlog.

单元测试已通过。Kejia 刷新并重新启用 gydd.com API key 后，Microlog 已接受一条脱敏的集成测试事件。

Status: code, tests, credentials, and live API validation are complete; the next scheduled run will use Microlog.

状态：代码、测试、凭据和实时 API 验证均已完成；下一次定时运行将使用 Microlog。
