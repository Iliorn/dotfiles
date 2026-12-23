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
# An aerc whose window was closed while it waited for a locked keyring lives on
# without a terminal (t480, 2026-12-23) and would take the mailto: links meant
# for the new one. No mail window is open here, so one without a tty is that.
for pid in $(pgrep -u "$(id -u)" -x aerc); do
    [ "$(ps -o tty= -p "$pid" | tr -d ' ')" = "?" ] && kill "$pid"
done
setsid -f alacritty --class "$class" --title Mail -e "$start" ${1:+"$1"} >/dev/null 2>&1
