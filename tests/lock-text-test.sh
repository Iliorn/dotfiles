#!/bin/sh
# The lock screen's text (hypr/.config/hypr/scripts/lock-text.sh).
# Run: sh tests/lock-text-test.sh
set -eu
t="$(dirname "$0")/../hypr/.config/hypr/scripts/lock-text.sh"
fail() { echo "FAIL: $*" >&2; exit 1; }

# A spread of times with every digit: six lines, no plain spaces (hyprlock would trim
# them), and all lines equally wide, or the letters fall apart.
for h in 00 01 09 12 17 20 23; do
    for m in 00 08 15 26 34 47 59; do
        "$t" clock "$h:$m" | python3 -c '
import sys
l = sys.stdin.read().splitlines()
assert len(l) == 6, l
assert len({len(x) for x in l}) == 1, l
assert not any(" " in x for x in l), l' || fail "clock $h:$m"
    done
done

d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
POWER_SUPPLY_DIR=$d "$t" status | grep -q % && fail "battery shown without one"
mkdir "$d/BAT0" "$d/BAT1"; echo 90 >"$d/BAT0/capacity"; echo 66 >"$d/BAT1/capacity"
POWER_SUPPLY_DIR=$d "$t" status | grep -q '78 %$' || fail "two batteries are not averaged"
"$t" host | grep -q '^[^@]*@[^@]*$' || fail host
echo ok
