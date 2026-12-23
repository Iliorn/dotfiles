#!/bin/sh
# How long since hoth last fetched from Garmin, as the colour of the heart in
# the bar: green within a day, yellow within a week, red after that, grey when
# hoth cannot be asked. Nothing about the measurements themselves
# (`helbred status --waybar` on hoth, over Tailscale SSH like kroner-status.sh).
out=$(timeout 8 ssh -o BatchMode=yes -o ConnectTimeout=5 hoth ".local/bin/helbred status --waybar" 2>/dev/null)
if [ -n "$out" ]; then
    printf '%s\n' "$out"
else
    printf '%s\n' '{"text": "helbred", "tooltip": "Helbred (super+H)\nhoth svarer ikke", "class": "offline"}'
fi
