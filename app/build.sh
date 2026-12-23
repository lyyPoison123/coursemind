#!/usr/bin/env bash
# Build the native macOS app bundle (SwiftUI) beside the project.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
APP="$ROOT/课堂知识库.app"
BIN="$APP/Contents/MacOS/CourseMind"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$ROOT/.build/tmp" "$ROOT/.build/modcache" "$ROOT/.build/clangcache"

# The Command Line Tools on this machine ship Swift 6.3.3 with an SDK whose
# swiftmodule was built by 6.3.2 (26.5 SDK); the 15.4 SDK is compatible.
# Keep module caches and temp files inside the workspace too (sandbox friendly).
SDK="/Library/Developer/CommandLineTools/SDKs/MacOSX15.4.sdk"
if [ ! -d "$SDK" ]; then
    SDK="$(xcrun --show-sdk-path)"
fi
export TMPDIR="$ROOT/.build/tmp"
export CLANG_MODULE_CACHE_PATH="$ROOT/.build/clangcache"

python3 - "$HERE/Info.plist.template" "$APP/Contents/Info.plist" "$ROOT" <<'PY'
import sys
src, dst, root = sys.argv[1:4]
s = open(src, encoding="utf-8").read().replace("__PROJECT_ROOT__", root)
open(dst, "w", encoding="utf-8").write(s)
PY

# The UI is a single SwiftUI module; @main lives in CourseMindApp.swift.
swiftc -parse-as-library -swift-version 5 -O \
    -target arm64-apple-macosx14.0 \
    -sdk "$SDK" \
    -module-cache-path "$ROOT/.build/modcache" \
    -Xcc -fmodules-cache-path="$ROOT/.build/clangcache" \
    -o "$BIN" \
    "$HERE"/Sources/*.swift \
    -framework SwiftUI -framework AppKit -framework WebKit \
    -framework UniformTypeIdentifiers

if [ -f "$HERE/AppIcon.icns" ]; then
    cp "$HERE/AppIcon.icns" "$APP/Contents/Resources/AppIcon.icns"
fi

# Offline math rendering assets (KaTeX 0.19.1, MIT) used by MathMarkdownView.
cp -R "$HERE/Assets/math" "$APP/Contents/Resources/math"

codesign --force --deep --sign - "$APP" >/dev/null
echo "Built $APP"
