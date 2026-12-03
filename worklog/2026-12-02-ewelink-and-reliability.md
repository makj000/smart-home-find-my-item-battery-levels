# 2026-11-30 to 2026-12-02 — eWeLink sensors, source isolation, Items-tab parsing

## Requests and decisions

1. 2026-11-30: the 12:00 run failed with "file not found" (missing `~/.config/kma/ewelink-oauth.json`). Kejia asked why, and whether a dry run had been done. None had: tests mocked the eWeLink call and the OAuth sign-in had never been completed.
   2026-11-30：12:00 的运行因 "file not found"（缺少 `~/.config/kma/ewelink-oauth.json`）失败。Kejia 问原因以及是否做过 dry run。没有做过：测试 mock 了 eWeLink 调用，OAuth 授权也从未完成。
2. Move the eWeLink app credential to a system-level location: now `~/.config/kma/ewelink.env`; the copies in door_latch and smart-home-dashboard-wiko were renamed to `.env.bak` and then deleted with Kejia's approval.
   把 eWeLink 应用凭据移到系统级位置：现为 `~/.config/kma/ewelink.env`；door_latch 和 smart-home-dashboard-wiko 中的副本先改名为 `.env.bak`，经 Kejia 批准后删除。
3. "make it so that in the future when there are more sensors added, they are monitored too": sensors are discovered by the `SNZB` product model.
   "以后新增的传感器也要被监控"：按 `SNZB` 产品型号自动发现传感器。
4. A failure in one source must not block the whole run (Kejia: "This shouldn't have blocked the whole process"). Find My and eWeLink are read independently; Telegram alerts carry the error text.
   一个数据源失败不能阻塞整次运行（Kejia："This shouldn't have blocked the whole process"）。Find My 和 eWeLink 独立读取，Telegram 提醒带具体错误原文。
5. Report (4a): "don't hide, still show a failure line". The dashboard counts were fixed the same way and deployed to the Wiko phone.
   报告（4a）："不要隐藏，仍显示一行失败提示"。仪表盘计数也按同样方式修复，并已部署到 Wiko 手机。
6. Docs: AGENTS.md now says Telegram instead of ntfy and covers eWeLink; DESIGN.md states the token is intended read-only, but the actual permission is set by eWeLink.
   文档：AGENTS.md 改为 Telegram（不再是 ntfy）并加入 eWeLink；DESIGN.md 写明令牌用意是只读，但实际权限由 eWeLink 决定。
7. The Telegram bot was renamed to "Battery Level": the variable is now `BATTERY_LEVEL_TELEGRAM_BOT_TOKEN`, the project chat ID was removed (it equaled the global one), and a missing token now raises an error.
   Telegram bot 改名为 "Battery Level"：变量改为 `BATTERY_LEVEL_TELEGRAM_BOT_TOKEN`，删除了项目 chat ID（与全局值相同），缺少 token 时会报错。
8. An open item detail card leaked the street address in as a fake item. Kejia: prevention matters more than fixing the one record. The parser now reads only rows after the Items tab. The stray rows were left to age out of the report rather than deleted.
   打开的物品详情卡片把街道地址误识别成物品。Kejia：防止再次发生比修这一条记录更重要。解析器现在只读取 Items 标签之后的行。误识别的记录没有删除，会自然从报告中消失。

## Status

- Commits: 1ecdf16, d8d39e3, 0267567, plus this parser fix. Dashboard: 9e8b0c6, bdabc24 (deployed 2026-12-02).
  提交：1ecdf16、d8d39e3、0267567，以及本次解析修复。仪表盘：9e8b0c6、bdabc24（2026-12-02 已部署）。
- The open-detail-card case was not reproduced live: on 2026-12-02 the export showed no card even with one opened.
  "详情卡片打开"的情况未能在真机上重现：2026-12-02 即使打开了卡片，导出中也没有出现。
- Follow-up: rename the project to Battery Check (folder, launchd job, push plist, dashboard `FIND_MY_DIR`, memory folder). Kejia: "later".
  后续：将项目改名为 Battery Check（目录、launchd 任务、推送 plist、仪表盘 `FIND_MY_DIR`、记忆目录）。Kejia："以后再做"。
