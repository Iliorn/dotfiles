#!/bin/sh
# kroner, the budget TUI, from any laptop: it runs on hoth over SSH (the bank
# data stays there), in an ordinary window rather than a dropdown, since
# kroner uses Esc itself to step back. super+B, rofi's "kroner" and the
# piggy bank in waybar all come here. A kroner window already open is
# focused instead of opening a second one. When it closes, waybar's piggy
# bank is asked again (signal 10) so it shows what was just changed.
if hyprctl clients | grep -q '^[[:space:]]*class: kroner$'; then
    exec "$(dirname "$0")/dispatch.sh" 'hl.dsp.focus({ window = "class:^(kroner)$" })' \
        focuswindow 'class:^(kroner)$' >/dev/null
fi
setsid -f sh -c 'alacritty --class kroner --title kroner -e ssh -t hoth .local/bin/kroner; pkill -RTMIN+10 waybar' >/dev/null 2>&1
