#!/bin/sh
# aerc, the mail client: super+P (P for post), rofi's "Mail", and every
# mailto: link, which arrives here as the argument. One window: if it is
# already open it gets focus, and a mailto: link becomes a new mail in it
# (aerc hands the link to the one that runs). start.py asks for the app
# password the first time on a machine.
class=mail
start="$HOME/.config/aerc/scripts/start.py"

if hyprctl clients | grep -q "^[[:space:]]*class: $class\$"; then
    [ -z "${1:-}" ] || aerc "$1" >/dev/null 2>&1
    exec "$(dirname "$0")/dispatch.sh" "hl.dsp.focus({ window = \"class:^($class)\$\" })" \
        focuswindow "class:^($class)\$" >/dev/null
fi
setsid -f alacritty --class "$class" --title Mail -e "$start" ${1:+"$1"} >/dev/null 2>&1
