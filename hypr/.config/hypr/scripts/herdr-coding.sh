#!/bin/sh
# herdr's "coding" session on hoth, where the Claude sessions run: super+A,
# or right-click on the hoth icon in waybar. One window: if it is already
# open, it gets focus instead of a second one.
#
# Over plain `ssh -t hoth`, not `herdr --remote hoth`: --remote needs the
# laptop's herdr to speak the same private protocol as hoth's server, and
# hoth's is held at 0.8.0 (ansible host_vars/hoth, herdr_hold) while the
# laptops update. hoth's own client always matches its server.
class=herdr-coding
dir=$(dirname "$0")

if hyprctl clients | grep -q "^[[:space:]]*class: $class\$"; then
    "$dir/dispatch.sh" "hl.dsp.focus({ window = \"class:^($class)\$\" })" \
        focuswindow "class:^($class)\$"
    exit 0
fi

setsid -f alacritty --class "$class" --title "herdr coding (hoth)" \
    -e ssh -t hoth .local/bin/herdr --session coding >/dev/null 2>&1
