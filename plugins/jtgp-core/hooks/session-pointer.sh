#!/usr/bin/env bash
set -uo pipefail
[ -d "$(pwd)/.jtgp" ] || exit 0
"${CLAUDE_PLUGIN_ROOT}/bin/jtgp" session >/dev/null 2>&1 || true
exit 0
