#!/usr/bin/env python3
"""Start aerc (hypr/scripts/mail.sh, super+P), after setting up what it needs.

The first time on a machine two things are missing, and both are done here so
nobody has to type commands for them (Mark, 2026-12-23):

  1. Gmail's app password. Asked for once, tried against Gmail, and kept in
     gnome-keyring under the name accounts.conf looks it up by.
  2. folder-map. Gmail names its folders in the account's language ("[Gmail]/
     All Mail", "[Gmail]/Alle mails"), but marks what each one is for. The map
     gives them the fixed names that accounts.conf and binds.conf use.

With folder-map in place this goes straight to aerc. `start.py --setup` does
both again: after a new app password, or a change of Gmail's language.
"""
import base64
import configparser
import getpass
import imaplib
import os
import re
import shlex
import ssl
import subprocess
import sys
from urllib.parse import unquote, urlsplit

HERE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "aerc")
MAP = os.path.join(HERE, "folder-map")
# What IMAP calls a folder's purpose (RFC 6154), and our name for it.
NAMES = {"\\all": "Arkiv", "\\trash": "Papirkurv", "\\sent": "Sendt", "\\drafts": "Kladder",
         "\\junk": "Spam", "\\flagged": "Stjerner", "\\important": "Vigtigt"}
LIST_RE = re.compile(rb'^\((?P<flags>[^)]*)\) (?:"[^"]*"|NIL) (?P<name>.+)$')


def account():
    conf = configparser.ConfigParser(interpolation=None)
    conf.read(os.path.join(HERE, "accounts.conf"), encoding="utf-8")
    acct = conf[conf.sections()[0]]
    url = urlsplit(acct["source"])
    return url, unquote(url.username), acct["source-cred-cmd"]


def stored_password(command):
    r = subprocess.run(["sh", "-c", command], capture_output=True, text=True)
    return r.stdout.strip("\n") if r.returncode == 0 else ""


def store_password(command, user, password):
    """The lookup command's attributes are what it is stored under."""
    attributes = shlex.split(command)[2:]
    subprocess.run(["secret-tool", "store", "--label=aerc " + user, *attributes],
                   input=password, text=True, check=True)


def login(url, user, password):
    context = ssl.create_default_context()
    if url.scheme.endswith("+insecure"):  # only the test's own server
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    box = imaplib.IMAP4_SSL(url.hostname, url.port or 993, ssl_context=context, timeout=20)
    box.login(user, password)
    return box


def decode(name):
    """IMAP's own UTF-7 ("&AOY-" is æ), which Python has no codec for."""
    def part(m):
        if not m.group(1):
            return "&"
        b64 = m.group(1).replace(",", "/")
        return base64.b64decode(b64 + "=" * (-len(b64) % 4)).decode("utf-16-be")
    return re.sub(r"&([^-]*)-", part, name)


def folder_map(lines):
    out = []
    for line in lines:
        m = LIST_RE.match(line) if isinstance(line, bytes) else None
        if not m:
            continue
        name = m["name"].decode("ascii", "replace")
        if name.startswith('"'):
            name = re.sub(r"\\(.)", r"\1", name[1:-1])
        for flag in m["flags"].decode().lower().split():
            if flag in NAMES:
                out.append("%s = %s\n" % (NAMES[flag], decode(name)))
    return "".join(sorted(out))


def ask_password(user):
    print("\n  Mail skal bruge et app-password til %s.\n" % user)
    print("  Lav et her (kræver totrinsbekræftelse):")
    print("  \033[36mhttps://myaccount.google.com/apppasswords\033[0m\n")
    # Google shows it in four groups; the spaces are not part of it.
    return "".join(getpass.getpass("  App-password: ").split())


def setup(again):
    url, user, command = account()
    password, asked = stored_password(command), False
    while True:
        if not password:
            password, asked = ask_password(user), True
            if not password:
                return False
        try:
            box = login(url, user, password)
            break
        except imaplib.IMAP4.error:
            print("\n  \033[31mGmail afviste passwordet.\033[0m")
            password = ""
        except OSError as e:
            print("\n  Kan ikke nå %s: %s" % (url.hostname, e))
            return False
    if asked:
        store_password(command, user, password)
    try:
        text = folder_map(box.list()[1])
    finally:
        box.logout()
    if not text:
        print("\n  Gmail sagde ikke, hvilke mapper der er arkiv og papirkurv.")
        return False
    tmp = MAP + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("# Written by scripts/start.py; `start.py --setup` makes it again.\n" + text)
    os.replace(tmp, MAP)
    return True


def main():
    args = sys.argv[1:]
    again = args[:1] == ["--setup"]
    if again:
        args = args[1:]
    if again or not os.path.exists(MAP):
        try:
            ready = setup(again)
        except (KeyboardInterrupt, EOFError):
            return 130
        if not ready:
            input("\n  Enter lukker vinduet. ")
            return 1
    os.execvp("aerc", ["aerc", *args])


if __name__ == "__main__":
    sys.exit(main())
