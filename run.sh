#!/usr/bin/env bash
# Wrapper: loads secrets/config from .env and runs server.py.
# Any arguments given to this script are passed straight through to server.py,
# e.g.: ./run.sh --fake-serial
#       ./run.sh --port /dev/ttyUSB0 --playlist PLsomeOtherPlaylist

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${SCRIPT_DIR}/.env"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE (expected YOUTUBE_API_KEY and YOUTUBE_PLAYLIST_ID)" >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

exec python3 "${SCRIPT_DIR}/server.py" "$@"
