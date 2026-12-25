#!/bin/sh
# The text on the lock screen (hyprlock.conf), one part per call:
#
#   lock-text.sh clock [HH:MM]   the time in ASCII block letters, six lines
#   lock-text.sh host            user@machine
#   lock-text.sh status          date and battery
#   lock-text.sh cursor          a block or a blank, in turn
#
# hyprlock runs this with the screen locked: print nothing private here.
set -eu

# hyprlock trims a command's output, which would pull the clock's first line
# out of step with the others, so blanks are no-break spaces (U+00A0).
nbsp=$(printf '\302\240')

glyph() {
    case "$1" in
    0) set -- ' ██████╗ ' '██╔═████╗' '██║██╔██║' '████╔╝██║' '╚██████╔╝' ' ╚═════╝ ' ;;
    1) set -- ' ██╗' '███║' '╚██║' ' ██║' ' ██║' ' ╚═╝' ;;
    2) set -- '██████╗ ' '╚════██╗' ' █████╔╝' '██╔═══╝ ' '███████╗' '╚══════╝' ;;
    3) set -- '██████╗ ' '╚════██╗' ' █████╔╝' ' ╚═══██╗' '██████╔╝' '╚═════╝ ' ;;
    4) set -- '██╗  ██╗' '██║  ██║' '███████║' '╚════██║' '     ██║' '     ╚═╝' ;;
    5) set -- '███████╗' '██╔════╝' '███████╗' '╚════██║' '███████║' '╚══════╝' ;;
    6) set -- ' ██████╗ ' '██╔════╝ ' '███████╗ ' '██╔═══██╗' '╚██████╔╝' ' ╚═════╝ ' ;;
    7) set -- '███████╗' '╚════██║' '    ██╔╝' '   ██╔╝ ' '   ██║  ' '   ╚═╝  ' ;;
    8) set -- ' █████╗ ' '██╔══██╗' '╚█████╔╝' '██╔══██╗' '╚█████╔╝' ' ╚════╝ ' ;;
    9) set -- ' █████╗ ' '██╔══██╗' '╚██████║' ' ╚═══██║' ' █████╔╝' ' ╚════╝ ' ;;
    :) set -- '   ' '██╗' '╚═╝' '██╗' '╚═╝' '   ' ;;
    *) return 1 ;;
    esac
    l1="$l1$1 " l2="$l2$2 " l3="$l3$3 " l4="$l4$4 " l5="$l5$5 " l6="$l6$6 "
}

clock() {
    rest=${1:-$(date +%H:%M)}
    l1='' l2='' l3='' l4='' l5='' l6=''
    while [ -n "$rest" ]; do
        tail=${rest#?}
        glyph "${rest%"$tail"}"
        rest=$tail
    done
    for l in "$l1" "$l2" "$l3" "$l4" "$l5" "$l6"; do
        printf '%s\n' "${l% }"
    done | sed "s/ /$nbsp/g"
}

# All batteries as one (the t480 has two). Nothing without a battery.
battery() {
    cat "${POWER_SUPPLY_DIR:-/sys/class/power_supply}"/BAT*/capacity 2>/dev/null |
        awk '{ sum += $1; n++ } END { if (n) printf "%d %%", sum / n + 0.5 }'
}

case "${1:-}" in
clock) clock "${2:-}" ;;
host) printf '%s@%s\n' "$(id -un)" "$(uname -n)" ;;
status)
    b=$(battery)
    printf '%s%s\n' "$(date +'%A %-d. %B')" "${b:+$nbsp$nbsp$b}"
    ;;
cursor)
    # Every call flips it, but calls less than 0.25 s apart are two screens
    # asking at once and get the same answer. Not by the time of day: hyprlock's
    # 500 ms are a little long, so the blink stuttered whenever they slid past a
    # half second. /proc/uptime is seconds with two decimals; without the point,
    # hundredths.
    state=${XDG_RUNTIME_DIR:?}/lock-cursor
    read -r now _ </proc/uptime
    now=${now%.*}${now#*.}
    read -r on at 2>/dev/null <"$state" || { on=0 at=0; }
    if [ $((now - at)) -ge 25 ]; then
        on=$((1 - on))
        echo "$on $now" >"$state"
    fi
    if [ "$on" = 1 ]; then echo █; else echo "$nbsp"; fi
    ;;
*) echo "usage: lock-text.sh clock [HH:MM] | host | status | cursor" >&2; exit 2 ;;
esac
