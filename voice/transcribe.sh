#!/bin/sh
# JARVIS local speech-to-text: any audio file (Telegram voice notes are ogg/opus) -> plain text on stdout.
# Runs whisper.cpp fully on this Mac; nothing is uploaded. Called by OpenClaw (tools.media.audio.models, type "cli").
set -eu
IN="$1"
MODEL="${JARVIS_WHISPER_MODEL:-$HOME/.local/share/jarvis/whisper/ggml-large-v3-turbo-q5_0.bin}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
/opt/homebrew/bin/ffmpeg -nostdin -loglevel error -y -i "$IN" -ar 16000 -ac 1 -c:a pcm_s16le "$TMP/a.wav"
/opt/homebrew/bin/whisper-cli -m "$MODEL" -l "${JARVIS_WHISPER_LANG:-tr}" -nt -np -f "$TMP/a.wav" 2>/dev/null | sed 's/^ *//' | grep -v '^$' || true
