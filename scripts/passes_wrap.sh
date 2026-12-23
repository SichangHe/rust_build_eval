#!/bin/bash
# RUSTC_WRAPPER: if $PASSES_LOG is set, compile with `-Ztime-passes` and append only the timing lines there.
# cargo would otherwise store them and replay them for crates it does not rebuild.
if [ -z "$PASSES_LOG" ] || [[ " $* " != *" --crate-name "* || " $* " == *" --crate-name ___ "* ]]; then exec "$@"; fi
err=$(mktemp)
"$@" -Ztime-passes 2> "$err"
rc=$?
grep '^time:' "$err" >> "$PASSES_LOG"
grep -v '^time:' "$err" >&2
rm -f "$err"
exit $rc
