#!/bin/bash
set -eu
# Each simulation owns just its own output directory.
[[ $RESULT_DIR == "$PWD/results/"* ]]
grep -qw l4vm=1 /proc/cmdline
L4_UID=$((2000 + $$))
chown "$L4_UID:$L4_UID" "$RESULT_DIR"
case $1 in
    init) args=(--stop-at=1ps); export LD_BIND_NOW=1 ;;
    bash) args=(--timing-info=1) ;;
    *) exit 2 ;;
esac
exec timeout -k 10 900 setpriv --reuid="$L4_UID" --regid="$L4_UID" --clear-groups --no-new-privs \
    --bounding-set=-all env HOME="$RESULT_DIR" LD_LIBRARY_PATH="/input:$LD_LIBRARY_PATH" \
    "$SST_ROOT/bin/sst" --output-directory="$RESULT_DIR" "${args[@]}" configs/standalone.py
