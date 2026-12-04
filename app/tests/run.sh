#!/bin/sh
# Screen-geometry self-test (unit cases + a live, permission-free check of this Mac's displays and mouse).
# Does not touch JARVIS.app, so its macOS permissions are kept. Same test: `~/Applications/JARVIS.app/Contents/MacOS/JARVIS --selftest-screen`.
set -eu
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${TMPDIR:-/tmp}/jarvis-geometry-test"
swiftc -O -o "$OUT" "$HERE/Geometry.swift" "$HERE/GeometrySelfTest.swift" "$HERE/tests/main.swift" -framework AppKit
"$OUT"
