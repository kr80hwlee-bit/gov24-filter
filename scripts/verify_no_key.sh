#!/usr/bin/env bash
# Keep the existing local/CI entry point. Credentials never enter command arguments.
set -eu
exec python3 "$(dirname "${BASH_SOURCE[0]}")/verify_no_key.py" "$@"
