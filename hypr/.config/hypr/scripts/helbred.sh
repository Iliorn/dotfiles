#!/bin/sh
# helbred, the health-data TUI, from any laptop: it runs on hoth over SSH
# (the data stays there), in an ordinary window rather than a dropdown, since
# helbred uses Esc itself to step back. super+P, rofi's "helbred" and the
# heart in waybar all come here. A helbred window already open is focused
# instead of opening a second one.
if hyprctl clients | grep -q '^[[:space:]]*class: helbred$'; then
    exec "$(dirname "$0")/dispatch.sh" 'hl.dsp.focus({ window = "class:^(helbred)$" })' \
        focuswindow 'class:^(helbred)$' >/dev/null
fi
setsid -f alacritty --class helbred --title helbred -e ssh -t hoth .local/bin/helbred >/dev/null 2>&1
