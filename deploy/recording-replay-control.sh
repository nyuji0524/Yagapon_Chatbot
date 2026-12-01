#!/usr/bin/env bash
# Compatibility entry point. New automation must call
# deploy/recording-reprocessing-control.sh with `reprocess-longest`.
set -Eeuo pipefail

action=${1:-replay-longest}
if [[ "$action" == replay-longest ]]; then
  action=reprocess-longest
fi
exec "$(dirname "$0")/recording-reprocessing-control.sh" "$action" "${@:2}"
