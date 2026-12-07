# 2026-12-06 — Exporter crash and focus / 导出程序崩溃与抢焦点

1. Kejia reported the 12:00 run "failed today". Cause: `find-my-exporter` crashed with a stack overflow (`findElement` recursed about 11,600 levels on a runaway Find My accessibility tree), so it wrote no output and Python reported "exporter produced no JSON". All 3 attempts crashed; the 2026-12-04 failure was most likely the same.
   Kejia 反馈今天 12:00 运行失败。原因：Find My 辅助功能树失控，`findElement` 递归约 11,600 层导致 exporter 栈溢出崩溃，没有输出。三次尝试都崩溃；2026-12-04 的失败很可能也是这个原因。
2. Kejia chose option 4a: quitting and reopening Find My fixed it. `check_batteries.py` now quits and relaunches Find My before retrying after a no-output (crash) attempt; test added.
   Kejia 选择 4a：退出并重开 Find My 后恢复正常。`check_batteries.py` 现在在无输出（崩溃）之后的重试前会先重启 Find My，并加了测试。
3. Kejia asked that the run not take focus away while he works. The exporter used `configuration.activates = true`; changed to `false` and removed the restore-focus code. The app was rebuilt and Kejia re-granted Accessibility.
   Kejia 要求运行时不要抢焦点。exporter 原来用 `configuration.activates = true`，已改为 `false` 并删除了还原焦点的代码。app 已重建，Kejia 已重新授予辅助功能权限。
4. Verified: with Find My running and from a cold start, the frontmost app stayed Orca for the whole run, today's 12 Find My items were recorded, and no new crash report was written. 30 tests pass.
   已验证：Find My 已运行和冷启动两种情况下，最前面的应用始终是 Orca；今天的 12 个 Find My 物品已记录，没有新的崩溃报告。30 个测试全部通过。
5. Open: the Swift `findElement` still has no recursion depth limit; the restart is a workaround. Add a depth limit at the next rebuild that is needed anyway.
   未完成：Swift 的 `findElement` 仍没有递归深度上限，重启只是绕过办法。下次因其他原因必须重建时再加上深度上限。
