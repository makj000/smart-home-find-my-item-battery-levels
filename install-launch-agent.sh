#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
LABEL="local.battery-level"
LEGACY_LABELS=("com.kma.find-my-battery" "local.find-my-battery")
PLIST_NAME="$LABEL.plist"
DESTINATION="$HOME/Library/LaunchAgents/$PLIST_NAME"
DOMAIN="gui/$(id -u)"

if [[ ! -d "$PROJECT_DIR/Find My Battery.app" ]]; then
    "$PROJECT_DIR/build.sh"
fi
mkdir -p "$HOME/Library/LaunchAgents" "$PROJECT_DIR/logs"

/usr/bin/python3 - "$DESTINATION" "$PROJECT_DIR" "$LABEL" <<'PY'
import plistlib
import sys
from pathlib import Path

destination = Path(sys.argv[1])
project_dir = Path(sys.argv[2])
label = sys.argv[3]
configuration = {
    "Label": label,
    "ProgramArguments": [str(project_dir / "run.sh")],
    "StartCalendarInterval": {"Hour": 12, "Minute": 0},
    "StandardOutPath": str(project_dir / "logs" / "check.log"),
    "StandardErrorPath": str(project_dir / "logs" / "error.log"),
}
with destination.open("wb") as file:
    plistlib.dump(configuration, file)
PY

for LEGACY_LABEL in "${LEGACY_LABELS[@]}"; do
    launchctl bootout "$DOMAIN/$LEGACY_LABEL" 2>/dev/null || true
    rm -f "$HOME/Library/LaunchAgents/$LEGACY_LABEL.plist"
done
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$DESTINATION"

echo "Installed daily check for 12:00 PM."
echo "Run once now to grant Accessibility access:"
echo "  open '$PROJECT_DIR/Find My Battery.app'"
