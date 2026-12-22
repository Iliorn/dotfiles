# Dotfiles

Personal configuration files for my CachyOS / Arch Linux setup, managed with [GNU Stow](https://www.gnu.org/software/stow/).

The machines themselves are owned by Ansible, in the private `Iliorn/ansible`
repo: it installs every package, runs stow, sets the login shell, seeds the
host-local files and enables the services. This repo holds the configs, and
`i` is the bootstrap that gets a blank machine far enough for Ansible to
reach it.

## From zero on a fresh install

### 1. Fix the keyboard

A fresh install often boots with a US keymap even on a Danish keyboard. Run
this before anything else; it is only letters and a space, so it is easy to
type with the wrong keymap:

```
sudo loadkeys dk
```

In a Wayland desktop, set the keyboard to Danish in system settings instead.

### 2. Get online

From the TTY, over WiFi:

```bash
iwctl
[iwd] station wlan0 scan
[iwd] station wlan0 get-networks
[iwd] station wlan0 connect "Your Network"
[iwd] exit
```

### 3. Run the bootstrap

Two short commands, with no pipes and no `https://`, because they have to be
typed on a keyboard that may still be wrong:

```
curl -LO github.com/iliorn/dotfiles/raw/main/i
sh i
```

`i` installs the few packages Ansible needs to reach the machine (`git`,
`stow`, `python`, `tailscale`, `ansible-core`), clones this repo to
`~/dotfiles` and activates the pre-commit hook. It then prints the three
steps only you can do: name the machine, join the tailnet, add it to the
inventory.

### 4. Let Ansible do the rest

Packages, the stow run, the TTY keymap, `iwd` and `resolv.conf`, tjek, Claude
Code, the GTK theme, the login shell, the services and the git hook are all
Ansible's. Its `ONBOARDING.md` is the procedure; read it there, so there is
one copy.

```bash
ansible-playbook site.yml --limit <name> --check --diff -K   # look first
ansible-playbook site.yml --limit <name> --tags packages -K  # then one tag at a time
```

Once a `--check` run reports `changed=0`, hoth's fleet-push keeps dotfiles,
settings and tjek current whenever the laptop is online.

### Three things only you can do

1. **Reboot once**, to pick up the TTY keymap (`KEYMAP=dk`) and the greeter.
2. **`rclone config`** to create the `dropbox` and `onedrive` remotes (the
   OAuth flow needs a browser), then
   `systemctl --user restart rclone-{dropbox,onedrive}.service`.
3. **The aerc Gmail password.** The tracked account file is only a template,
   and the secret must be created on each laptop. Enter the app password at
   the prompt rather than in the command:
   ```bash
   install -Dm600 ~/dotfiles/aerc/.config/aerc/accounts.conf.example \
                  ~/.config/aerc/accounts.conf
   secret-tool store --label="aerc Gmail" service aerc \
                     account mail@example.com
   stat -c '%a %n' ~/.config/aerc/accounts.conf   # should say 600
   ```
   Never rename the example to `accounts.conf` inside this repo or commit a
   password.

## Notes on what Ansible installs

Facts that are easy to trip over when doing a piece by hand:

- **AUR packages** are never built by Ansible, because `paru` runs its own
  interactive sudo, which Ansible cannot answer. The list is `packages_aur`
  in the Ansible repo, and Ansible reports on each run whether a build is
  behind. Build them yourself, e.g. `paru -S libsearpc seafile
  seafile-client`. Without `paru`, build it once from the AUR:
  `git clone --depth=1 https://aur.archlinux.org/paru.git /tmp/paru`, then
  `cd /tmp/paru && makepkg -si`.
- **cliphist** records nothing by itself: its two `wl-paste --watch`
  processes are started from Hyprland's autostart, so history begins at login.
- **`ly`** ships only the templated `ly@.service`, so `systemctl enable ly`
  fails; the unit is `ly@tty2`.
- **TLP must not be installed** beside `power-profiles-daemon`, which CachyOS
  ships active. They are mutually exclusive, and TLP would silently break the
  Waybar profile picker.
- **`ttf-jetbrains-mono-nerd` is required.** Without it Waybar's icons fall
  back to Adwaita's.
- **The icon theme** is `BeautyLine` (AUR: `beautyline`), set in
  `gtk-3.0/settings.ini`. dconf outranks `settings.ini` for many GTK apps, so
  also run `gsettings set org.gnome.desktop.interface icon-theme 'BeautyLine'`;
  that is per-user state this repo does not track.
- **`gnome-keyring`** backs `secret-tool`. Without it `secret-tool` fails
  with "The name is not activatable" and aerc cannot authenticate.
- **`iwd/main.conf`** is a system file, not stowed: it belongs at
  `/etc/iwd/main.conf` (Ansible copies it), and `iwd` needs a restart after.
- **tjek** is public and installs from a GitHub release
  (`gh release download --repo iliorn/tjek --pattern tjek --dir
  ~/.local/bin`, then `chmod +x`). `U` inside the app updates it. Waybar's
  tjek module reads `tjek stats --format=waybar` and refreshes when
  `tjek-waybar-refresh.path` sees `tasks.db` change, with a 5-minute poll as
  a fallback.

## Setup overview

| Component        | Program                  |
|------------------|--------------------------|
| Browser          | Zen Browser              |
| Window manager   | Hyprland                 |
| Terminal         | Alacritty                |
| Shell            | Fish                     |
| Editor           | Helix                    |
| File manager     | Superfile (in Alacritty) |
| App launcher     | Rofi                     |
| Status bar       | Waybar                   |
| Notifications    | Dunst                    |
| Wallpaper        | awww + waypaper          |
| Login manager    | Ly                       |
| Screen locker    | Hyprlock + Hypridle      |
| Screenshots      | Grim + Slurp + Satty     |
| Clipboard        | wl-clipboard + cliphist  |
| OSD              | SwayOSD                  |
| Colour picker    | Hyprpicker               |
| Bluetooth        | Blueman + bluetui        |
| WiFi             | iwd + systemd-resolved   |
| Cloud sync       | Rclone                   |
| Task manager     | tjek (Bubble Tea TUI)    |
| Mail             | aerc                     |
| AI CLI           | mods                     |
| Resource monitor | Btop                     |
| System info      | Fastfetch                |

## Palette and font

Nord is the default palette, set in JetBrainsMono Nerd Font, with a corner
radius of 8. Anything added later should match these rather than bring a new
colour scheme. The programs listed under Themes below follow the chosen
palette; any other stays Nord whatever theme is chosen.

| Role                  | Hex       |
|-----------------------|-----------|
| bg                    | `#2E3440` |
| bg-alt                | `#3B4252` |
| bg-sel                | `#434C5E` |
| muted                 | `#4C566A` |
| dim                   | `#6B7688` |
| fg                    | `#D8DEE9` |
| fg-soft               | `#E5E9F0` |
| fg-bright             | `#ECEFF4` |
| red                   | `#BF616A` |
| orange                | `#D08770` |
| yellow                | `#EBCB8B` |
| green                 | `#A3BE8C` |
| teal                  | `#8FBCBB` |
| cyan                  | `#88C0D0` |
| blue                  | `#81A1C1` |
| deep-blue             | `#5E81AC` |
| purple                | `#B48EAD` |

## Themes

Waybar, rofi, dunst, alacritty, helix, btop, hyprlock, GTK 3/4 apps and the
Hyprland window borders follow one palette, chosen with `hypr/.config/hypr/scripts/theme.sh`. Nord,
Gruvbox Dark, Catppuccin Mocha, Tokyo Night and Everforest Dark are included;
Nord is the default and looks as it did before themes existed.

A palette is a file in `hypr/.config/hypr/themes/`: shell `KEY="#rrggbb"`
lines for the UI roles (`BG`, `BG_SEL`, `LINE`, `ACCENT`, `RED`, ...) and the 16
terminal colours (`ANSI0`..`ANSI15`), plus `HELIX`, which is a name and not a
colour (see below). `theme.sh` renders it into nine generated, gitignored
files, one per program (two for GTK), each of which the tracked config reads:

| Program   | Generated file                                    |
|-----------|---------------------------------------------------|
| Waybar    | `~/.config/waybar/theme.css`                      |
| rofi      | `~/.local/share/rofi/themes/theme-colors.rasi`    |
| dunst     | `~/.config/dunst/dunstrc.d/90-theme.conf`         |
| alacritty | `~/.config/alacritty/theme.toml`                  |
| Hyprland  | `~/.config/hypr/state/theme.lua`                  |
| helix     | `~/.config/helix/themes/current.toml`             |
| btop      | `~/.config/btop/themes/current.theme`             |
| hyprlock  | `~/.config/hypr/state/hyprlock-colors.conf`       |
| GTK 3     | `~/.config/gtk-3.0/theme.css`                     |
| GTK 4     | `~/.config/gtk-4.0/theme.css`                     |

The choice is saved in `~/.local/state/theme/current`, per machine.

```
theme.sh list          id and name of every palette
theme.sh current       the saved id (nord if none)
theme.sh set <id>      save, render and reload what is running
theme.sh apply         render the saved choice again and reload
theme.sh ensure        render only if a file is missing; no reload
```

`ensure` runs from Hyprland's autostart before waybar, and is safe over SSH
with no graphical session. alacritty reloads its imports itself, rofi reads
the theme on every run, and the rest are signalled by `set`/`apply`.

helix and btop are the exceptions: they are not signalled, so a running one
keeps its old colours until it is restarted (in helix, `:config-reload` is
enough). helix cannot take a palette, only a theme, so `current.toml` is one
line, `inherits = "<HELIX>"`, naming the built-in helix theme that suits the
palette (`nord`, `gruvbox`, `catppuccin_mocha`, `tokyonight`,
`everforest_dark`). btop's `current.theme` is built from the palette roles.
The tracked configs say `theme = "current"` and `color_theme = "current"`.

hyprlock and GTK are not signalled either. hyprlock reads its colours each time
it starts: `hyprlock.conf` does `source = ./state/hyprlock-colors.conf`
(relative to the config file), which defines `$fg`, `$fg_bright`, `$accent` and
`$red`; the wallpaper and its blur are not themed. A missing file is only a
logged error and hyprlock falls back to its own colours, so `ensure` matters
here. For GTK, the tracked `gtk.css` in each directory is just
`@import url("theme.css");` (resolved next to it), and the generated file holds
the `@define-color` lines that adw-gtk3 and libadwaita read. Running GTK apps
keep their old colours until they are restarted.

To add a palette, copy a file in `themes/`, give it a new lowercase id as the
file name, change `NAME` and the colours, and that is all:
`theme.sh list` and the menu pick it up. `theme.sh` refuses a file with a
missing key or a value that is not `#rrggbb`, and a `HELIX` that is not
lowercase letters, digits, `_` and `-` (it must also name a theme that helix
has).

### The system button

The right-most waybar module still shows the power-profile glyph, but a click
opens `scripts/systemmenu.sh`: power profile, theme (a second list, current one
marked), network (`impala`), bluetooth (`bluetui`) and sound (`wiremix` in a
terminal, or `pavucontrol` where wiremix is not installed yet), Foto
(`scripts/foto-menu.sh`: pick a developed film roll on hoth, then a frame by
its preview, and make it lighter/darker/warmer/colder or turn it; hoth's
`foto-juster` writes the roll's `justering.txt` and develops the frame
again), sending to hoth, and the power menu. The waybar sound module opens the same, and a
click on the clock opens `calcurse`.

## Applying the configs with Stow

Ansible does this for you; by hand:

```bash
git clone https://github.com/Iliorn/dotfiles.git ~/dotfiles
cd ~/dotfiles
stow --target="$HOME" aerc alacritty autostart btop codebook dunst fastfetch fish gtk helix hypr lazygit micro mimeapps mods obsidian rofi satty starship superfile swayosd systemd waybar waypaper wireplumber
```

or one package at a time, e.g. `stow --target="$HOME" hypr`. Stow symlinks
each package's files into `$HOME`. If a config already exists there, move it
aside first, or stow refuses.

### Host-local Hyprland config

Monitor layout lives in `~/.config/hypr/host.lua`, which is gitignored because
it differs per laptop. `hyprland.lua` loads it. On a new machine Ansible seeds
it from `hypr_host_lua` in its own `group_vars` and never overwrites it
afterwards. By hand:

```bash
cp hypr/.config/hypr/host.example.lua ~/.config/hypr/host.lua
$EDITOR ~/.config/hypr/host.lua
```

Hyprland reads `hyprland.lua` whenever it exists (0.55 onwards; 0.57 reads
nothing else). `hyprland.conf`, `host.conf` and `state/screens.conf` are the
old format and stay only until every laptop has restarted onto the Lua config.
Until then a change to the config goes into both.

## Keybindings

| Shortcut                  | Action                                 |
|---------------------------|----------------------------------------|
| `Super + Q`               | Open terminal (Alacritty)              |
| `Super + W`               | Open browser (Zen Browser)             |
| `Super + E`               | Open file manager (Superfile)          |
| `Super + T`               | Open tjek                              |
| `Super + M`               | Open ncspot                            |
| `Super + B`               | Open kroner (budget, on hoth over SSH) |
| `Super + P`               | Open helbred (health, on hoth over SSH) |
| `Super + Space`           | App launcher (Rofi)                    |
| `Super + C`               | Close active window                    |
| `Super + F`               | Fullscreen                             |
| `Super + V`               | Toggle floating                        |
| `Super + Shift + Escape`  | Lock screen + suspend                  |
| `Super + Shift + M`       | Exit Hyprland                          |
| `Super + Shift + N`       | Obsidian quick capture                 |
| `Super + H/J/K/L`         | Move focus (vim-style; arrow keys too) |
| `Super + Shift + H/J/K/L` | Resize window                          |
| `Super + 1–0`             | Switch workspace                       |
| `Super + Shift + 1–0`     | Move window to workspace               |
| `Super + S`               | Toggle scratchpad                      |
| `Super + Shift + S`       | Move to scratchpad                     |
| `Super + D`               | Dropdown terminal (started on demand)  |
| `Super + N`               | Notification history (Rofi, copies)    |
| `Print`                   | Screenshot (full screen)               |
| `Shift + Print`           | Screenshot (select area)               |
| `Ctrl + Shift + Print`    | Screenshot to clipboard                |
| `Super + Print`           | Screenshot, select area and annotate   |
| `Super + Shift + V`       | Clipboard history (Alt+Delete removes) |
| `Super + Shift + C`       | Pick a colour to the clipboard         |
