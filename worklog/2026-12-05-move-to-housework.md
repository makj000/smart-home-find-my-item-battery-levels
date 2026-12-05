# 2026-12-05 — Move under life/housework / 移入 life/housework

1. Telegram showed "Find My read failed: RuntimeError: Find My exporter produced no JSON". It came from the 2026-12-04 12:00 run (the only row in `source_failures`); the exporter wrote nothing on all 3 attempts. The 09:20 manual run that day and the 2026-12-05 12:00 run both worked, so it was a one-off failure and no code was changed.
   Telegram 报错 "Find My exporter produced no JSON" 来自 2026-12-04 12:00 的运行（`source_failures` 中唯一一条），三次尝试 exporter 都没有输出。当天 09:20 手动运行和 2026-12-05 12:00 运行都成功，属于偶发失败，未改代码。
2. Kejia moved the folder from `~/dev/life/battery-level` to `~/dev/life/housework/battery-level` at about 12:08, after that day's run, and asked to update everything accordingly.
   Kejia 在当天运行后（约 12:08）把文件夹从 `~/dev/life/battery-level` 移到 `~/dev/life/housework/battery-level`，并要求相应更新。
3. Done: re-ran `install-launch-agent.sh` so `local.battery-level` runs the new `run.sh` and logs to the new `logs/` (the app was not rebuilt, so Accessibility permission is kept); `DESIGN.md` path updated (commit `97c88af`, pushed); `~/dev/AGENTS.md` and `~/dev/portfolio-screening.md` updated.
   已完成：重新运行 `install-launch-agent.sh`，`local.battery-level` 改用新路径（未重建 app，辅助功能权限保留）；更新 `DESIGN.md`（提交 `97c88af`，已推送）以及 `~/dev` 下的两个文档。
4. Done: smart-home-dashboard commit `6177b0d` (on `main`, `Wiko` fast-forwarded, not pushed) points `local.wiko-battery-push` WatchPaths and `push-battery-to-phone.sh` at the new folder; the agent was reinstalled and its load run exited 0.
   已完成：smart-home-dashboard 提交 `6177b0d`（在 `main`，`Wiko` 已快进，未推送），手机电池推送的监视路径和脚本默认路径改为新文件夹；已重新安装该任务，加载时运行退出码为 0。
5. Open: first scheduled run from the new path is 2026-12-06 12:00. The pre-existing failing test `test_run_emits_sanitized_completion_event` was not rechecked.
   未完成：新路径的首次定时运行在 2026-12-06 12:00，待验证；之前就存在的失败测试未重新检查。
