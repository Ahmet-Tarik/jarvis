#!/bin/sh
# JARVIS local text-to-speech: speak.sh <output.wav> <text> -> WAV file. Runs Piper fully on this Mac; the reply
# text is not sent anywhere. Called by OpenClaw (tts.providers."tts-local-cli").
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
OUT="$1"
shift
VOICE="${JARVIS_PIPER_VOICE:-$HOME/.local/share/jarvis/piper/tr_TR-dfki-medium.onnx}"
printf '%s\n' "$*" | "$ROOT/.venv/bin/piper" -m "$VOICE" --length-scale "${JARVIS_PIPER_PACE:-0.95}" -f "$OUT" >/dev/null 2>&1
