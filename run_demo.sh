#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ "$#" -eq 0 ]; then echo 'Specify --mock (offline), --archil (rules), or --archil --llm (confirmed free model).' >&2; exit 2; fi
exec python3 hub.py run "$@"
