#!/bin/sh
# Builds mac/Squirrel.app from main.swift. Run: sh mac/build.sh
set -e
cd "$(dirname "$0")"
APP=Squirrel.app
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"
cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Squirrel</string>
  <key>CFBundleIdentifier</key><string>local.squirrel.spotlight</string>
  <key>CFBundleExecutable</key><string>Squirrel</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSUIElement</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
EOF
swiftc -O -swift-version 5 main.swift -o "$APP/Contents/MacOS/Squirrel"
codesign --force --sign - "$APP"
echo "built $(pwd)/$APP"
