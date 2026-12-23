#!/bin/sh
# Stops squirrel and removes it from login items. Your data (squirrel.db, Keychain items) is kept.
U="$(id -u)"
for job in com.squirrel com.squirrel.spotlight; do
  launchctl bootout "gui/$U/$job" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/$job.plist"
done
echo "squirrel stopped and removed from login items."
