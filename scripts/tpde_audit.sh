#!/bin/bash
# RUSTC_WRAPPER counting TPDE fallbacks: compile with `-Zllvm-tpde=only`; if that fails, log why and use `-Zllvm-tpde`.
# Appends `only CRATE` or `fallback CRATE: ERROR` to $TPDE_LOG. Output is held back so cargo sees only the final attempt.
name=
for a in "$@"; do [ "$prev" = --crate-name ] && name=$a; prev=$a; done
if [ -z "$name" ] || [ "$name" = ___ ]; then exec "$@"; fi
args=()
for a in "$@"; do [ "$a" = -Zllvm-tpde ] && a=-Zllvm-tpde=only; args+=("$a"); done
err=$(mktemp)
trap 'rm -f "$err"' EXIT
if "${args[@]}" 2> "$err"; then
    echo "only $name" >> "$TPDE_LOG"
    cat "$err" >&2
else
    echo "fallback $name: $(grep -o 'Failed to compile module [^ ]* with TPDE' "$err" | sort -u | wc -l) modules named; $(grep -o '"message":"[^"]*"' "$err" | grep -v warning | head -3 | tr '\n' ' ')" >> "$TPDE_LOG"
    "$@"
fi
