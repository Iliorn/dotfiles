#!/usr/bin/env python3
"""Tests for hypr/.config/hypr/scripts/sd-import.py: python3 tests/sd-import-test.py

Runs the real program in a pty against a card and a "hoth" that are both
temporary folders: a fake ssh runs its command locally with HOME set to hoth's
folder, and the real rsync and sha256sum do the work. udisksctl, findmnt and
systemctl are fakes that only write down that they were called.

What matters most here is what is still on the card afterwards.
"""
import fcntl
import importlib.util
import os
import pty
import re
import select
import shutil
import signal
import struct
import sys
import tempfile
import termios
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "../hypr/.config/hypr/scripts/sd-import.py")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

FAKE_SSH = """#!/bin/bash
[ -e "$T/ssh-down" ] && { echo "ssh: connect to host hoth: timed out" >&2; exit 255; }
while [ "$1" = -o ]; do shift 2; done
shift
cd "$T/hoth"
export HOME=$T/hoth
cmd="$*"
case "$cmd" in
*"sha256sum -c"*) [ -e "$T/on-check" ] && . "$T/on-check" ;;
*"cat >> "*)      [ -e "$T/no-handover" ] && exit 1 ;;
esac
exec bash -c "$cmd"
"""
FAKE_RSYNC = """#!/bin/bash
[ "$1" = --server ] && exec "$REAL_RSYNC" "$@"
[ -e "$T/rsync-fails" ] && { echo "rsync: connection unexpectedly closed" >&2; exit 12; }
exec "$REAL_RSYNC" ${BWLIMIT:+--bwlimit=$BWLIMIT} "$@"
"""


class Case(unittest.TestCase):
    size = (109, 16)  # the dropdown on the x220s, the smallest screen
    env = {}

    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t)
        self.card = os.path.join(self.t, "NIKON Z6II")
        self.hoth = os.path.join(self.t, "hoth")
        self.seen = os.path.join(self.hoth, ".local/state/foto-import/seen.tsv")
        os.makedirs(os.path.dirname(self.seen))
        self.put("bin/ssh", FAKE_SSH, 0o755)
        self.put("bin/rsync", FAKE_RSYNC, 0o755)
        self.put("bin/findmnt", "#!/bin/sh\necho /dev/fake\n", 0o755)
        for name in ("udisksctl", "systemctl"):
            self.put("bin/" + name, '#!/bin/sh\necho "%s $*" >> "$T/calls"\n' % name, 0o755)
        self.photos = {
            "DCIM/100NZ6II/DSC_0001.NEF": b"a" * 300000,
            "DCIM/100NZ6II/DSC_0002.NEF": b"b" * 200000,
            "DCIM/100NZ6II/med mellemrum æ.JPG": b"c" * 5000,
            "DCIM/100NZ6II/back\\slash.JPG": b"d" * 100,
            "DCIM/100NZ6II/tom.JPG": b"",
            "PRIVATE/AVCHD/BDMV/STREAM/00001.MTS": b"e" * 70000,
        }
        self.other = {
            "DCIM/100NZ6II/DSC_0002.THM": b"x",
            "DCIM/100NZ6II/.hidden.JPG": b"x",
            "PRIVATE/AVCHD/BDMV/INDEX.BDM": b"x",
            "MISC/readme.txt": b"x",
        }
        for path, data in {**self.photos, **self.other}.items():
            self.put(os.path.join("NIKON Z6II", path), data)

    def put(self, path, data, mode=0o644):
        full = os.path.join(self.t, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        os.chmod(full, mode)

    def files(self, root):
        found = {}
        for folder, _, names in os.walk(root):
            for name in names:
                full = os.path.join(folder, name)
                with open(full, "rb") as f:
                    found[os.path.relpath(full, root)] = f.read()
        return found

    def run_it(self, *script, timeout=20):
        """script: (text to wait for, keys to send then), ... Returns (rc, output)."""
        env = dict(os.environ, T=self.t, REAL_RSYNC=shutil.which("rsync"), TERM="xterm-256color",
                   XDG_STATE_HOME=os.path.join(self.t, "state"),
                   PATH=os.path.join(self.t, "bin") + ":" + os.environ["PATH"], **self.env)
        pid, fd = pty.fork()
        if pid == 0:
            os.execvpe(sys.executable, [sys.executable, SCRIPT, self.card], env)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", self.size[1], self.size[0], 0, 0))
        out, mark, todo, end = "", 0, list(script), time.time() + timeout
        raw = b""
        try:
            while True:
                if time.time() > end:
                    self.fail("timed out waiting for %r; screen:\n%s" % (todo[:1], self.frames(out)[-1]))
                if select.select([fd], [], [], 0.1)[0]:
                    try:
                        chunk = os.read(fd, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    raw += chunk
                    out = raw.decode("utf-8", "replace")
                if todo and todo[0][0] in ANSI.sub("", out[mark:]):
                    mark = len(out)
                    keys = todo.pop(0)[1]
                    time.sleep(0.15)
                    os.write(fd, keys.encode())
        finally:
            try:
                os.kill(pid, signal.SIGKILL if time.time() > end else 0)
            except OSError:
                pass
            _, status = os.waitpid(pid, 0)
            os.close(fd)
        self.assertEqual(todo, [], "the program ended early:\n" + self.frames(out)[-1])
        return os.waitstatus_to_exitcode(status), out

    def frames(self, out):
        return [ANSI.sub("", f).replace("\r", "") for f in out.split("\x1b[H")[1:]] or [out]

    def calls(self):
        try:
            with open(os.path.join(self.t, "calls")) as f:
                return f.read()
        except OSError:
            return ""

    def batches(self):
        root = os.path.join(self.hoth, "foto-indbakke")
        return [os.path.join(root, x) for x in os.listdir(root)] if os.path.isdir(root) else []

    def assert_card_untouched(self):
        self.assertEqual(self.files(self.card), {**self.photos, **self.other})

    def assert_not_recorded(self):
        self.assertFalse(os.path.exists(self.seen))
        for b in self.batches():
            self.assertFalse(os.path.exists(os.path.join(b, ".done")))

    # --- What it does ---

    def test_import_and_keep(self):
        rc, out = self.run_it(("importerer til hoth", "\n"), ("beholder dem", "\n"),
                              ("skubber kortet ud", "\n"))
        self.assertEqual(rc, 0)
        self.assert_card_untouched()
        [batch] = self.batches()
        self.assertRegex(os.path.basename(batch), r"^\d{8}-\d{6}-NIKON_Z6II$")
        self.assertEqual(self.files(batch), {**self.photos, ".done": b""})
        with open(self.seen, encoding="utf-8") as f:
            self.assertEqual(sorted(f.read().splitlines()),
                             sorted("%s\t%d" % (os.path.basename(p), len(d)) for p, d in self.photos.items()))
        self.assertIn("systemctl --user start --no-block foto-sort.service", self.calls())
        self.assertIn("udisksctl unmount -b /dev/fake", self.calls())
        # It would switch off a built-in card reader until the next boot.
        self.assertNotIn("power-off", self.calls())
        self.assertIn("100 %", self.frames(out)[-1])
        self.assertIn("6 af 6 filer på kortet (5 billeder og 1 video", ANSI.sub("", out))

    def test_delete_takes_only_the_imported(self):
        # DSC_0001 was imported before: not copied again, and not deleted now.
        self.put("hoth/.local/state/foto-import/seen.tsv", "DSC_0001.NEF\t300000\n")
        rc, _ = self.run_it(("importerer til hoth", "\n"), ("beholder dem", "j"),
                            ("Slet 5 filer fra kortet?", "\n"), ("slettet fra kortet", "\n"))
        self.assertEqual(rc, 0)
        old = "DCIM/100NZ6II/DSC_0001.NEF"
        self.assertEqual(self.files(self.card), {**self.other, old: self.photos[old]})
        self.assertNotIn(old, self.files(self.batches()[0]))

    def test_delete_regretted(self):
        self.run_it(("importerer til hoth", "\n"), ("beholder dem", "j"),
                    ("Slet 6 filer fra kortet?", "n"), ("skubber kortet ud", "\n"))
        self.assert_card_untouched()

    def test_nothing_new(self):
        self.put("hoth/.local/state/foto-import/seen.tsv",
                 "".join("%s\t%d\n" % (os.path.basename(p), len(d)) for p, d in self.photos.items()))
        rc, _ = self.run_it(("Intet nyt at importere", "\n"))
        self.assertEqual(rc, 0)
        self.assertEqual(self.batches(), [])
        self.assertIn("udisksctl unmount", self.calls())
        self.assert_card_untouched()

    def test_escape_declines(self):
        rc, _ = self.run_it(("importerer til hoth", "\x1b"))
        self.assertEqual(rc, 0)
        self.assertEqual((self.batches(), self.calls()), ([], ""))

    # --- What must never cost a photo ---

    def test_damaged_on_hoth(self):
        self.put("on-check", 'f=$(find "$T/hoth/foto-indbakke" -name DSC_0002.NEF); printf X | dd of="$f" conv=notrunc 2>/dev/null\n')
        rc, _ = self.run_it(("importerer til hoth", "\n"), ("Kontrollen fejlede", "\n"))
        self.assertEqual(rc, 1)
        self.assert_card_untouched()
        self.assert_not_recorded()

    def test_missing_on_hoth(self):
        self.put("on-check", 'find "$T/hoth/foto-indbakke" -name DSC_0002.NEF -delete\n')
        rc, _ = self.run_it(("importerer til hoth", "\n"), ("Kontrollen fejlede", "\n"))
        self.assertEqual(rc, 1)
        self.assert_card_untouched()
        self.assert_not_recorded()

    def test_check_that_says_nothing_is_not_ok(self):
        self.put("on-check", "exit 0\n")
        rc, _ = self.run_it(("importerer til hoth", "\n"), ("Kontrollen fejlede", "\n"))
        self.assertEqual(rc, 1)
        self.assert_not_recorded()

    def test_copy_fails(self):
        self.put("rsync-fails", "")
        rc, out = self.run_it(("importerer til hoth", "\n"), ("Kopieringen fejlede", "\n"))
        self.assertEqual(rc, 1)
        self.assertIn("connection unexpectedly closed", ANSI.sub("", out))
        self.assert_card_untouched()
        self.assert_not_recorded()

    def test_hoth_away(self):
        self.put("ssh-down", "")
        rc, _ = self.run_it(("hoth svarer ikke", "\n"))
        self.assertEqual(rc, 1)
        self.assert_card_untouched()

    def test_handover_fails(self):
        self.put("no-handover", "")
        rc, _ = self.run_it(("importerer til hoth", "\n"), ("kunne ikke meldes klar", "\n"))
        self.assertEqual(rc, 1)
        self.assert_card_untouched()
        self.assert_not_recorded()


class Progress(unittest.TestCase):
    def test_both_rsyncs(self):
        """The same line from rsync 3.5.0 (hoth) and 3.5.2 (the laptops)."""
        spec = importlib.util.spec_from_file_location("sd_import", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for line, want in (
                (b"         300000  52%  209.61kB/s    0:00:01 (xfr#1, to-chk=1/2)", (b"300000", b"1")),
                (b"         300000B  52%  214644B/s    0:00:01 (xfr#1, to-chk=1/2)", (b"300000", b"1")),
                (b"          32768B   0%       0B/s    0:00:00  ", (b"32768", None))):
            self.assertEqual(module.PROGRESS_RE.match(line).groups(), want)


class Slow(Case):
    """A copy slow enough to watch."""
    env = {"BWLIMIT": "200"}

    def test_keys_during_the_copy_answer_nothing(self):
        self.run_it(("importerer til hoth", "\n"), ("Kopierer      1 af 6", "j\nj\n"),
                    ("beholder dem", "\n"), ("skubber kortet ud", "\x1b"))
        self.assert_card_untouched()

    def test_progress_moves_and_never_goes_back(self):
        _, out = self.run_it(("importerer til hoth", "\n"), ("beholder dem", "\n"), ("skubber kortet ud", "\x1b"))
        seen = [int(x) for x in re.findall(r"(\d+) %", ANSI.sub("", out))]
        self.assertEqual(seen, sorted(seen))
        self.assertGreater(len(set(seen)), 5)
        self.assertIn("tilbage", ANSI.sub("", out))

    def test_fits_the_window(self):
        for size in ((109, 16), (153, 23), (60, 14)):
            with self.subTest(size=size):
                self.size = size
                shutil.rmtree(os.path.join(self.hoth, "foto-indbakke"), ignore_errors=True)
                if os.path.exists(self.seen):
                    os.remove(self.seen)
                _, out = self.run_it(("importerer til hoth", "\n"), ("beholder dem", "\n"),
                                     ("skubber kortet ud", "\x1b"))
                # The first frames may be drawn before the pty has its size.
                for frame in self.frames(out)[3:]:
                    lines = frame.split("\n")
                    self.assertLessEqual(len(lines), size[1] + 1, frame)
                    self.assertLessEqual(max(map(len, lines)), size[0], frame)


# Slow is a Case only for its setup: do not run Case's own tests again in it.
for name in [n for n in dir(Case) if n.startswith("test_")]:
    setattr(Slow, name, None)

if __name__ == "__main__":
    unittest.main()
