#!/bin/sh
# What hoth's fleet-push has waiting for this laptop: nothing (a green icon),
# a count of things that need a sudo run, or a failed last push. While a run is
# on: turning arrows and how far it is.
# Asked over Tailscale SSH (fleet-status, from the ansible repo's
# roles/fleet_push), like hoth-status.sh.
#
#   fleet-status.sh        one JSON line for waybar (custom/fleet)
#   fleet-status.sh run    the module's click, in a terminal: the run that is
#                          on, else what waits (asks for the sudo password),
#                          else how the last run went
#
# The laptop's name is its tailnet name, which is what the ansible inventory
# and fleet-push go by; the hostname is only the fallback.
host=$(tailscale status --json 2>/dev/null |
    python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].split(".")[0])' 2>/dev/null)
[ -n "$host" ] || host=$(uname -n)

if [ "${1:-}" = run ]; then
    # The icon turns white while the run is on: ask the bar a few seconds
    # in, once hoth has set its marker.
    ( sleep 3; pkill -RTMIN+9 -x waybar 2>/dev/null ) &
    # The daily sudo popup from fleet-push runs in a tmux session HERE
    # (socket "fleet", session "sudo"; its open.sh). If one is going, the
    # click shows that instead: closing the popup only hid it.
    if command -v tmux >/dev/null && tmux -L fleet has-session -t sudo 2>/dev/null; then
        tmux -L fleet attach-session -t sudo
        pkill -RTMIN+9 -x waybar 2>/dev/null
        exit 0
    fi
    # The run lives in a tmux session on hoth (fleet-status there), so Esc
    # only detaches this view and the next click shows the same run again.
    # The session asks its own "Enter lukker" at the end; this script only
    # pauses when hoth could not be reached at all.
    # 255 is ssh's own failure; anything else came from hoth's side.
    # The theme's name goes along, so the screen drawn there matches here.
    theme=$(cat "${XDG_STATE_HOME:-$HOME/.local/state}/theme/current" 2>/dev/null | tr -cd 'a-z0-9-')
    ssh -t -o ConnectTimeout=5 hoth ".local/bin/fleet-status $host --run $theme"
    if [ $? -eq 255 ]; then
        printf '\nhoth svarer ikke over SSH. Enter lukker. '
        read -r _
    fi
    # Ask the bar to look again now (custom/fleet's "signal": 9), so a run
    # that cleared everything shows green at once.
    pkill -RTMIN+9 -x waybar 2>/dev/null
    exit 0
fi

# Unreachable hoth is hoth-status.sh's to show; this one just stays hidden.
out=$(timeout 8 ssh -o BatchMode=yes -o ConnectTimeout=5 hoth ".local/bin/fleet-status $host --waybar" 2>/dev/null)
printf '%s\n' "${out:-{\"text\": \"\"\}}"

# While a run is on, ask the bar to look again in a few seconds, so the
# percentage moves and the icon turns green when it ends. The lock keeps it to
# one of these at a time: waybar runs this script once per screen, and every
# one of them starting its own would double for each round.
case "$out" in
*'"class": "running"'*)
    setsid -f flock -n "${XDG_RUNTIME_DIR:-/tmp}/fleet-status.lock" \
        sh -c 'sleep 3; pkill -RTMIN+9 -x waybar' >/dev/null 2>&1
    ;;
esac
