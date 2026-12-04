# 2026-12-04 — Rename find-my to battery-level / 改名为 battery-level

1. Kejia chose the folder name `~/dev/life/battery-level` (option "8a") and asked to "rename launchd task accordingly to be consistent".
   Kejia 选定文件夹名 `~/dev/life/battery-level`，并要求 launchd 任务一起改名。
2. Done: folder moved with the move-project skill (Claude memory folder moved too); launchd label `local.find-my-battery` → `local.battery-level` (commit `0121b4a`, installer removes both old labels); smart-home-dashboard `Wiko` push script and `local.wiko-battery-push` WatchPaths point at the new folder (commit `d365c36`, reloaded); `~/dev/AGENTS.md` and `~/dev/portfolio-screening.md` updated.
   已完成：文件夹、记忆文件夹、launchd 任务名、电池推送路径和文档引用都已更新。
3. Kept on purpose: app bundle ID `local.find-my-battery` (macOS permissions), Microlog app name `find-my-battery`, GitHub repo name, phone folder `data/find-my`, variable `FIND_MY_DIR`.
   有意保留：应用 bundle ID、Microlog 应用名、GitHub 仓库名、手机数据文件夹和变量名。
4. Open: first real run at 12:00 on 2026-12-04 not yet verified (Find My permission after the move, push to the phone). Pre-existing failing test `test_run_emits_sanitized_completion_event` (KeyError `find_my_status`), not caused by the rename.
   未完成：2026-12-04 12:00 的首次真实运行尚待验证；有一个改名前就存在的失败测试。
