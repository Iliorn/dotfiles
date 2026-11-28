#!/bin/sh
# The budget as a piggy bank in the bar: green with what is left this month
# (carry-over from earlier months included, as on kroner's budget screen),
# yellow under 10 % of the month's budget, red with a minus when over, a
# "· n" for new lines waiting for review. Grey when hoth cannot be asked.
#
# The numbers come from kroner on hoth (`kroner status --waybar`, the ansible
# repo's roles/kroner installs it); the bank data never leaves hoth. Asked
# over Tailscale SSH like hoth-status.sh, every 5 minutes, and at once when
# the kroner window closes (signal 10, from scripts/kroner.sh).
out=$(timeout 8 ssh -o BatchMode=yes -o ConnectTimeout=5 hoth ".local/bin/kroner status --waybar" 2>/dev/null)
if [ -n "$out" ]; then
    printf '%s\n' "$out"
else
    printf '%s\n' '{"text": "", "tooltip": "kroner: hoth svarer ikke", "class": "offline"}'
fi
