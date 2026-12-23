#!/usr/bin/env python3
"""The SD import window (opened by sd-detect.sh when a camera card mounts):

    sd-import.py <mount path>

Finds the files on the card hoth has not had yet, copies them to hoth's
inbox (~/foto-indbakke/<time>-<card>/), checks every one with sha256 on
hoth, records them as imported, and only then offers to delete them from
the card. Hoth sorts and develops from the inbox (the ansible repo's
roles/foto_sort). Step 1 of the SD -> Immich workflow, 2026-11-01.

"New" = name + size not in hoth's ~/.local/state/foto-import/seen.tsv, so
a card imported before only offers what was shot since.

One screen that is redrawn (Mark, 2026-12-23; before that a bash script that
printed lines): a gradient bar like fleet-progress's, the steps, and one cell
per file that lights up as it is copied and turns green once hoth has checked
it. The colours are the desktop theme's (../themes, theme.sh). The work runs in
a thread and only writes to State; the main thread draws it and reads the keys.

Esc never arrives here from the dropdown: alacritty closes the window on it
(dropdown.sh). It is handled anyway, for a run in an ordinary terminal.

Tests: tests/sd-import-test.py.
"""
import collections
import hashlib
import os
import re
import select
import shlex
import shutil
import stat
import subprocess
import sys
import termios
import threading
import time
import tty

HOTH = os.environ.get("FOTO_HOTH", "hoth")
SEEN = ".local/state/foto-import/seen.tsv"
# A laptop that loses its network must end in an error, not a spinner forever.
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
       "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3"]

# The camera's own index and thumbnail files.
SKIP = (".thm", ".lrv", ".ctg", ".bin", ".dat", ".ind", ".ini", ".xml", ".db")
VIDEO = (".mts", ".m2ts", ".mp4", ".mov", ".avi")

# How much of the bar each step fills: roughly how long it takes.
COPY, READ, CHECK = 0.84, 0.08, 0.08

SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
EIGHTHS = " ▏▎▍▌▋▊▉"
RESET, BOLD = "\x1b[0m", "\x1b[1m"


# --- Colours ---------------------------------------------------------------

NORD = {"BG": "#2E3440", "BG_ALT": "#3B4252", "LINE": "#4C566A", "FG": "#D8DEE9",
        "FG_BRIGHT": "#ECEFF4", "RED": "#BF616A", "ORANGE": "#D08770",
        "YELLOW": "#EBCB8B", "GREEN": "#A3BE8C", "CYAN": "#88C0D0",
        "BLUE": "#81A1C1", "TEAL": "#8FBCBB"}


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def load_theme():
    """The palette theme.sh last chose; Nord for anything missing."""
    colours = dict(NORD)
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    try:
        with open(os.path.join(state, "theme/current")) as f:
            name = f.read().strip()
        if re.fullmatch(r"[a-z0-9-]+", name):
            themes = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../themes")
            with open(os.path.join(themes, name)) as f:
                for key, value in re.findall(r'^(\w+)="(#[0-9A-Fa-f]{6})"', f.read(), re.M):
                    if key in colours:
                        colours[key] = value
    except OSError:
        pass
    c = {k: rgb(v) for k, v in colours.items()}
    # The palettes' own MUTED is too dark to read as text.
    c["DIM"] = mix(c["FG"], c["BG"], 0.25)
    return c


C = load_theme()
GRADIENT = [C["BLUE"], C["CYAN"], C["TEAL"], C["GREEN"]]
FAIL_GRADIENT = [C["ORANGE"], C["RED"]]


def fg(c):
    return "\x1b[38;2;%d;%d;%dm" % c


def bg(c):
    return "\x1b[48;2;%d;%d;%dm" % c


def gradient_at(stops, t):
    t = min(max(t, 0.0), 1.0) * (len(stops) - 1)
    i = min(int(t), len(stops) - 2)
    return mix(stops[i], stops[i + 1], t - i)


# --- Text ------------------------------------------------------------------

def clip(text, width):
    return text if len(text) <= width else text[:max(width - 1, 0)] + "…"


def show(path):
    """A file name for the screen, whatever bytes the camera gave it."""
    name = os.fsencode(os.path.basename(path)).decode("utf-8", "replace")
    return "".join(ch if ch.isprintable() else "?" for ch in name)


def fmt_time(s):
    return "%d:%02d" % (int(s) // 60, int(s) % 60)


def fmt_size(n):
    if n >= 1e9:
        return ("%.1f GB" % (n / 1e9)).replace(".", ",")
    return "%d MB" % round(n / 1e6) if n >= 1e6 else "%d kB" % round(n / 1e3)


def plural(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


# --- The work --------------------------------------------------------------

class Failed(Exception):
    """Something went wrong; the text is shown, and nothing is deleted."""

    def __init__(self, text, details=""):
        super().__init__(text)
        self.details = [x.strip() for x in details.splitlines() if x.strip()]


class State:
    """What the screen shows. The worker writes, the main thread draws."""

    def __init__(self, label):
        self.label = label
        self.files = 0      # every photo and video on the card
        self.new = []       # (relative path, size), hoth has not had these
        self.steps = [[name, "waiting", ""] for name in
                      ("Finder nye", "Kopierer", "Kontrollerer", "Sorterer")]
        self.frac = 0.0
        self.copied = 0     # files copied, and files checked on hoth
        self.checked = 0
        self.deleted = 0
        self.started = None
        self.ended = None
        self.failed = None

    def step(self, i, status, text=None):
        self.steps[i][1] = status
        if text is not None:
            self.steps[i][2] = text

    @property
    def total(self):
        return sum(size for _, size in self.new)


def wanted(path):
    """Is this one of the camera's photos or videos?

    Every file in DCIM, whatever the make or format, less hidden files and
    SKIP; and the videos some cameras keep beside it in PRIVATE (AVCHD, Sony's
    M4ROOT), where the rest is the camera's database. hoth files every photo
    and video format and names anything else in its push.
    """
    name = os.path.basename(path).lower()
    if name.startswith("."):
        return False
    if path.startswith("PRIVATE/"):
        return name.endswith(VIDEO)
    return not name.endswith(SKIP)


def scan(mount):
    """[(path relative to the card, size)], sorted."""
    found = []
    for top in ("DCIM", "PRIVATE"):
        for folder, _, names in os.walk(os.path.join(mount, top)):
            for name in names:
                full = os.path.join(folder, name)
                path = os.path.relpath(full, mount)
                if not wanted(path):
                    continue
                try:
                    st = os.lstat(full)
                except OSError as e:
                    raise Failed("%s på kortet kan ikke læses." % show(path), str(e))
                if stat.S_ISREG(st.st_mode):
                    found.append((path, st.st_size))
    return sorted(found, key=lambda f: os.fsencode(f[0]))


def seen_key(path, size):
    return os.fsencode(os.path.basename(path)) + b"\t%d" % size


def ssh(command, data=b""):
    return subprocess.run(SSH + [HOTH, command], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def find_new(state, mount):
    state.step(0, "running", "læser kortet og spørger hoth")
    files = scan(mount)
    r = ssh("cat %s 2>/dev/null; true" % SEEN)
    if r.returncode != 0:
        raise Failed("hoth svarer ikke, så der kan ikke importeres nu.",
                     r.stderr.decode("utf-8", "replace"))
    seen = set(r.stdout.split(b"\n"))
    new = [f for f in files if seen_key(*f) not in seen]
    state.files, state.new = len(files), new
    if not new:
        text = "ingen nye, %s på kortet" % plural(len(files), "fil", "filer")
    else:
        videos = sum(1 for path, _ in new if path.lower().endswith(VIDEO))
        kinds = [plural(n, one, many) for n, one, many in
                 ((len(new) - videos, "billede", "billeder"), (videos, "video", "videoer")) if n]
        text = "%d af %s på kortet (%s, %s)" % (
            len(new), plural(len(files), "fil", "filer"), " og ".join(kinds), fmt_size(state.total))
    state.step(0, "done", text)


# rsync 3.5.2 (the laptops) writes the byte count as "32768B", older ones "32768".
PROGRESS_RE = re.compile(rb"^\s*(\d+)B?\s+\d+%\s+\S+/s\s+[\d:]+(?:\s+\(xfr#(\d+),)?")


def copy(state, mount, inbox):
    total, count = max(state.total, 1), len(state.new)
    state.step(1, "running", "")
    # Plain digits (--no-h); each file's name on its own line as it starts.
    p = subprocess.Popen(
        ["rsync", "-a", "--no-h", "--from0", "--files-from=-", "--outbuf=L",
         "--info=progress2,name1", "-e", shlex.join(SSH), "./", "%s:%s/" % (HOTH, inbox)],
        cwd=mount, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    errors = []
    drain = threading.Thread(target=lambda: errors.append(p.stderr.read()), daemon=True)
    drain.start()
    try:
        p.stdin.write(b"".join(os.fsencode(path) + b"\0" for path, _ in state.new))
        p.stdin.close()
    except BrokenPipeError:
        pass  # rsync is gone already; its exit code says why

    names = {os.fsencode(path) for path, _ in state.new}
    current, buf = "", b""
    speed = collections.deque(maxlen=40)  # (time, bytes): the last few seconds
    while chunk := os.read(p.stdout.fileno(), 65536):
        *lines, buf = re.split(rb"[\r\n]", buf + chunk)
        for line in lines:
            if line in names:
                current = show(os.fsdecode(line))
                continue
            m = PROGRESS_RE.match(line)
            if not m:
                continue
            done = min(int(m.group(1)), total)
            if m.group(2):
                state.copied = min(int(m.group(2)), count)
            state.frac = COPY * done / total
            speed.append((time.monotonic(), done))
            bits = ["%d af %d" % (min(state.copied + 1, count), count), current]
            seconds, moved = (b - a for a, b in zip(speed[0], speed[-1]))
            if seconds > 0.5 and moved > 0:
                rate = moved / seconds
                bits += ["%d MB/s" % round(rate / 1e6), "%s tilbage" % fmt_time((total - done) / rate)]
            state.step(1, "running", "   ".join(b for b in bits if b))
    rc = p.wait()
    drain.join()
    if rc != 0:
        raise Failed("Kopieringen fejlede. Intet er slettet fra kortet; prøv igen.",
                     b"".join(errors).decode("utf-8", "replace"))
    state.copied, state.frac = count, COPY
    state.step(1, "done", "%s, %s" % (plural(count, "fil", "filer"), fmt_size(state.total)))


def sum_line(digest, path):
    """A line as sha256sum writes it, its escapes for odd names included."""
    name = os.fsencode(path)
    odd = name.replace(b"\\", b"\\\\").replace(b"\n", b"\\n").replace(b"\r", b"\\r")
    return (b"\\" if odd != name else b"") + digest.encode() + b"  " + odd + b"\n"


def verify(state, mount, inbox):
    total, count, done, sums = max(state.total, 1), len(state.new), 0, []
    for path, _ in state.new:
        state.step(2, "running", "læser kortet   %s" % show(path))
        h = hashlib.sha256()
        try:
            with open(os.path.join(mount, path), "rb") as f:
                while block := f.read(1 << 20):
                    h.update(block)
                    done += len(block)
                    state.frac = COPY + READ * min(done / total, 1)
        except OSError as e:
            raise Failed("%s på kortet kan ikke læses. Intet er slettet." % show(path), str(e))
        sums.append(sum_line(h.hexdigest(), path))

    state.step(2, "running", "sha256 på hoth")
    # A temporary file, so sending the list and reading the answers cannot
    # block each other. One "<name>: OK" line per file, as it is checked.
    p = subprocess.Popen(
        SSH + [HOTH, "cd ~/%s && LC_ALL=C stdbuf -oL sha256sum -c - 2>&1" % shlex.quote(inbox)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def send():
        try:
            p.stdin.write(b"".join(sums))
            p.stdin.close()
        except OSError:
            pass

    threading.Thread(target=send, daemon=True).start()
    ok, bad = 0, []
    for line in p.stdout:
        if line.rstrip(b"\n").endswith(b": OK"):
            ok += 1
            state.checked = ok
            state.frac = COPY + READ + CHECK * ok / count
            state.step(2, "running", "sha256 på hoth   %d af %d" % (ok, count))
        else:
            bad.append(line.decode("utf-8", "replace"))
    # Both: a clean exit, and an OK for every single file.
    if p.wait() != 0 or ok != count:
        raise Failed("Kontrollen fejlede. Intet er slettet fra kortet.", "".join(bad))
    state.step(2, "done", "%s på hoth" % ("filen er ens" if count == 1 else "alle %d filer er ens" % count))


def hand_over(state, inbox):
    """Record the files as imported and let hoth's foto-sort have them.

    .done marks the batch complete and checked; foto-sort files it into
    ~/Billeder and develops any negatives, and a push says when it is done.
    """
    state.step(3, "running", "")
    keys = b"".join(seen_key(*f) + b"\n" for f in state.new)
    r = ssh("cat >> %s && touch ~/%s/.done" % (SEEN, shlex.quote(inbox)), keys)
    if r.returncode != 0:
        raise Failed("Filerne er på hoth, men kunne ikke meldes klar til sortering. Intet er slettet.",
                     r.stderr.decode("utf-8", "replace"))
    # A start that fails is no harm: foto-sort's timer takes the batch.
    ssh("systemctl --user start --no-block foto-sort.service")
    state.step(3, "done", "hoth er i gang og sender en push, når det er færdigt")


def run_import(state, mount, inbox):
    state.started = time.monotonic()
    r = ssh("mkdir -p ~/%s ~/%s" % (shlex.quote(inbox), os.path.dirname(SEEN)))
    if r.returncode != 0:
        raise Failed("Kunne ikke oprette indbakken på hoth.", r.stderr.decode("utf-8", "replace"))
    copy(state, mount, inbox)
    verify(state, mount, inbox)
    hand_over(state, inbox)
    state.frac = 1.0
    state.ended = time.monotonic()


def delete(state, mount):
    for path, _ in state.new:
        try:
            os.unlink(os.path.join(mount, path))
        except FileNotFoundError:
            pass
        except OSError as e:
            raise Failed("%s kunne ikke slettes fra kortet." % show(path), str(e))
        state.deleted += 1
    os.sync()


def eject(mount):
    """Unmount, so the card can be pulled straight out (Mark, 2026-11-03).
    udiskie does not mount it again until it is put back in.

    Never `udisksctl power-off`: it takes the READER off the USB bus, not the
    card, and the t480's is built in, so no card was seen after it (2026-12-23).
    """
    dev = subprocess.run(["findmnt", "-n", "-o", "SOURCE", "--target", mount],
                         stdout=subprocess.PIPE, text=True).stdout.strip()
    os.chdir("/")
    os.sync()
    if subprocess.run(["udisksctl", "unmount", "-b", dev],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        raise Failed("Kunne ikke skubbe kortet ud (er en fil på det åben?).")


# --- The screen ------------------------------------------------------------

def bar(width, frac, stops, now, moving):
    cells = frac * width
    full, part = int(cells), int(cells % 1 * 8)
    band = (now * 0.6) % 1.6 - 0.3  # a soft light moving along the filled part
    out = []
    for i in range(width):
        c = gradient_at(stops, i / max(width - 1, 1))
        d = abs(i / max(full, 1) - band)
        if moving and d < 0.15:
            c = mix(c, (255, 255, 255), 0.35 * (1 - d / 0.15))
        if i < full:
            out.append(fg(c) + "█")
        elif i == full and part:
            out.append(fg(c) + bg(C["BG_ALT"]) + EIGHTHS[part] + RESET)
        else:
            out.append(fg(C["BG_ALT"]) + "█")
    return "".join(out) + RESET


def cells(state, width, rows, frame):
    """One cell per file; with more files than room, each stands for several."""
    n = len(state.new)
    slots = min(n, max(width // 2, 1) * rows)
    out, line = [], ""
    for i in range(slots):
        first, last = i * n // slots, (i + 1) * n // slots
        if state.deleted >= last:
            mark = fg(C["LINE"]) + "□"
        elif state.checked >= last:
            mark = fg(C["GREEN"]) + "■"
        elif state.copied >= last:
            mark = fg(C["BLUE"]) + "■"
        elif state.steps[1][1] == "running" and first <= state.copied:
            mark = fg(C["YELLOW"] if frame // 5 % 2 else C["LINE"]) + "■"
        else:
            mark = fg(C["LINE"]) + "■"
        line += mark + " "
        if (i + 1) % max(width // 2, 1) == 0 or i == slots - 1:
            out.append(line + RESET)
            line = ""
    return out


class Screen:
    def __init__(self, state):
        self.state = state
        self.frame = 0
        self.shown = 0.0  # the bar's length now, on its way to state.frac
        self.fd = sys.stdin.fileno()
        self.old = None

    def __enter__(self):
        self.old = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        sys.stdout.write("\x1b[?25l\x1b[2J")
        return self

    def __exit__(self, *_):
        termios.tcsetattr(self.fd, termios.TCSAFLUSH, self.old)
        sys.stdout.write("\x1b[?25h" + RESET + "\n")
        sys.stdout.flush()

    def draw(self, footer=()):
        s, now = self.state, time.monotonic()
        cols, rows = shutil.get_terminal_size((100, 16))
        w = max(cols - 4, 30)
        moving = any(status == "running" for _, status, _ in s.steps)

        clock = fmt_time((s.ended or now) - s.started) if s.started else ""
        title = clip(s.label, w - 16)
        out = ["", BOLD + fg(C["FG_BRIGHT"]) + "SD-kort" + RESET + "  " + fg(C["CYAN"]) + title + RESET
               + " " * max(w - 9 - len(title) - len(clock), 1) + fg(C["DIM"]) + clock + RESET, ""]

        # rsync reports once a second: the bar glides there instead of jumping.
        # It is never at 100 % before the import is really over.
        self.shown = self.shown + (s.frac - self.shown) * 0.15 if moving else s.frac
        pct = "%3d %%" % (100 if self.shown >= 1 else min(int(self.shown * 100), 99))
        out += [bar(w - len(pct) - 2, self.shown, FAIL_GRADIENT if s.failed else GRADIENT, now, moving)
                + "  " + fg(C["FG_BRIGHT"]) + pct + RESET, ""]

        for name, status, text in s.steps:
            mark, col = {
                "waiting": (fg(C["DIM"]) + "·", C["DIM"]),
                "running": (fg(C["CYAN"]) + SPINNER[self.frame % len(SPINNER)], C["FG_BRIGHT"]),
                "done": (fg(C["GREEN"]) + "✓", C["FG"]),
                "failed": (fg(C["RED"]) + "✗", C["RED"]),
            }[status]
            out.append(mark + " " + fg(col) + name.ljust(14) + fg(C["FG"] if status == "running" else C["DIM"])
                       + clip(text, w - 16) + RESET)
        out.append("")

        # What is left of the window after the footer goes to the cells.
        room = min(rows - len(out) - len(footer) - 2, 3)
        if s.new and room > 0:
            out += cells(s, w, room, self.frame) + [""]
        out += footer
        out = out[:rows]
        sys.stdout.write("\x1b[H" + "\n".join("  " + x + "\x1b[K" for x in out) + "\x1b[J")
        sys.stdout.flush()
        self.frame += 1

    def work(self, job, *args, footer=()):
        """Run job in a thread and draw until it ends. True if it went well."""
        error = []

        def target():
            try:
                job(*args)
            except Failed as e:
                error.append(e)
            except Exception as e:  # a bug must end in text, not a dead screen
                error.append(Failed("Uventet fejl. Intet mere er gjort.", repr(e)))

        t = threading.Thread(target=target, daemon=True)
        t.start()
        while t.is_alive():
            self.draw(footer)
            t.join(0.08)
        if error:
            self.state.failed = error[0]
            self.state.ended = time.monotonic()
            for step in self.state.steps:
                if step[1] == "running":
                    step[1] = "failed"
        return not error

    def ask(self, keys, *footer):
        """Wait for one of keys. Esc, and a closed terminal, end the program."""
        # Keys pressed while the work ran answer nothing asked since.
        termios.tcflush(self.fd, termios.TCIFLUSH)
        while True:
            self.draw(footer)
            if not select.select([self.fd], [], [], 0.2)[0]:
                continue
            key = os.read(self.fd, 64)
            if key in (b"", b"\x04", b"\x1b"):
                raise SystemExit(0)
            key = key.decode("utf-8", "replace").lower().replace("\r", "\n")
            if key in keys:
                return key

    def give_up(self):
        lines = [fg(C["RED"]) + BOLD + str(self.state.failed) + RESET]
        width = max(shutil.get_terminal_size((100, 16))[0] - 4, 30)
        lines += [fg(C["DIM"]) + clip(x, width) + RESET for x in self.state.failed.details[-3:]]
        self.ask("\n", *lines, hint(("Enter", "lukker")))
        return 1


def hint(*pairs):
    return "   ".join(BOLD + fg(C["YELLOW"]) + key + RESET + " " + fg(C["FG"]) + text + RESET
                      for key, text in pairs)


def say(text, colour="FG"):
    return fg(C[colour]) + text + RESET


def main():
    if len(sys.argv) != 2:
        print("usage: sd-import.py <mount path>", file=sys.stderr)
        return 2
    mount = os.path.abspath(sys.argv[1])
    label = os.path.basename(mount)
    # The card's label goes into a path on hoth: only safe characters (a Nikon
    # card is "NIKON Z6II", and the space broke the remote commands in testing).
    inbox = "foto-indbakke/%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), re.sub(r"[^A-Za-z0-9._-]", "_", label))
    state = State(show(label))

    with Screen(state) as screen:
        if not screen.work(find_new, state, mount):
            return screen.give_up()

        if state.new:
            screen.ask("\n", hint(("Enter", "importerer til hoth"), ("Esc", "ikke nu")))
            if not screen.work(run_import, state, mount, inbox):
                return screen.give_up()

            count = plural(len(state.new), "fil", "filer")
            result = say("%s er på hoth." % count, "GREEN")
            if screen.ask("j\n", result, hint(("J", "sletter dem fra kortet"), ("Enter", "beholder dem"))) == "j":
                # Two keys to delete, as when it was typed "j" and Enter.
                if screen.ask("jn\n", say("Slet %s fra kortet?" % count, "YELLOW"),
                              hint(("Enter", "sletter"), ("N", "beholder dem"))) != "n":
                    if not screen.work(delete, state, mount, footer=[say("Sletter fra kortet ...")]):
                        return screen.give_up()
                    result = say("%s er på hoth og slettet fra kortet." % count, "GREEN")
        else:
            state.frac = 1.0
            result = say("Intet nyt at importere.")

        screen.ask("\n", result, hint(("Enter", "skubber kortet ud"), ("Esc", "lader det sidde")))
        if not screen.work(eject, mount, footer=[say("Skubber kortet ud ...")]):
            return screen.give_up()
        screen.draw([say("Kortet er skubbet ud og kan tages ud.", "GREEN")])
        time.sleep(2)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
