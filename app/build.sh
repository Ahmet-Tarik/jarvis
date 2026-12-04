#!/bin/sh
# Builds ~/Applications/JARVIS.app (menu bar app, no Dock icon) from main.swift, Control.swift, Geometry.swift and friends; then run `JARVIS --selftest-screen`. Re-run after editing the source.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Applications/JARVIS.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$HERE/JARVIS.icns" "$APP/Contents/Resources/JARVIS.icns"
printf '%s' "$(cd "$HERE/.." && pwd -P)" > "$APP/Contents/Resources/source-root.txt"
swiftc -O -o "$APP/Contents/MacOS/JARVIS" "$HERE/main.swift" "$HERE/Control.swift" "$HERE/ApprovalPanel.swift" "$HERE/Mic.swift" "$HERE/Geometry.swift" "$HERE/GeometrySelfTest.swift" -framework AppKit -framework WebKit -framework ApplicationServices -framework AVFoundation
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>JARVIS</string>
<key>CFBundleDisplayName</key><string>JARVIS</string>
<key>CFBundleIdentifier</key><string>local.jarvis.menubar</string>
<key>CFBundleExecutable</key><string>JARVIS</string>
<key>CFBundleIconFile</key><string>JARVIS</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0</string>
<key>CFBundleVersion</key><string>2</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>LSUIElement</key><true/>
<key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>JARVIS, bastığınızda söylediklerinizi bu Mac'te yazıya çevirmek için mikrofonu kullanır.</string>
</dict></plist>
PLIST
# Sign with the stable local identity "JARVIS Local Signing" (self-signed cert in the login keychain, created
# 2026-11-30). macOS ties Accessibility / Screen Recording / folder grants to the signature: with this identity
# they survive rebuilds; with an ad-hoc signature (-) every rebuild looks like a new app and resets them.
IDENTITY="JARVIS Local Signing"
if security find-certificate -c "$IDENTITY" >/dev/null 2>&1; then
  codesign --force --identifier local.jarvis.menubar --sign "$IDENTITY" "$APP"
else
  echo "warning: '$IDENTITY' not in keychain, signing ad-hoc (permissions will reset)" >&2
  codesign --force --sign - "$APP" >/dev/null 2>&1 || true
fi
touch "$APP"
echo "built $APP"
