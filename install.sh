#!/bin/sh
# Builds the panel app and makes squirrel start at login (server + ⌘Space panel).
# Safe to run again after pulling changes. Undo with ./uninstall.sh
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$(command -v python3)"
LA="$HOME/Library/LaunchAgents"
U="$(id -u)"

sh "$DIR/mac/build.sh"
mkdir -p "$LA"

cat > "$LA/com.squirrel.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.squirrel</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DIR/app.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DIR/squirrel.log</string>
  <key>StandardErrorPath</key><string>$DIR/squirrel.log</string>
</dict></plist>
PLIST

cat > "$LA/com.squirrel.spotlight.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.squirrel.spotlight</string>
  <key>ProgramArguments</key><array><string>$DIR/mac/Squirrel.app/Contents/MacOS/Squirrel</string></array>
  <key>RunAtLoad</key><true/>
  <!-- restart after a crash, but stay closed after Quit from the menu bar -->
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ProcessType</key><string>Interactive</string>
</dict></plist>
PLIST

for job in com.squirrel com.squirrel.spotlight; do
  launchctl bootout "gui/$U/$job" 2>/dev/null || true
  # bootout returns before the old copy has fully stopped; wait for it
  i=0; while launchctl print "gui/$U/$job" >/dev/null 2>&1 && [ $i -lt 50 ]; do sleep 0.1; i=$((i+1)); done
  launchctl bootstrap "gui/$U" "$LA/$job.plist"
done
echo "squirrel is running: http://localhost:4004  ·  ⌘Space for the panel"
