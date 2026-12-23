#!/usr/bin/env python3
"""Open the mail on stdin in the browser (b in aerc, see binds.conf).

For mails that make no sense as text. aerc's own :open opens the part on
screen, which is the text one whenever a mail has both, and leaves out the
pictures that travel inside the mail.

The file goes in XDG_RUNTIME_DIR: memory, readable by this user only, gone at
logout. Scripts in the mail are switched off. Pictures on the sender's server
are fetched, as in any webmail that shows them, so the sender can see that.
"""
import base64
import email
import email.policy
import html
import os
import re
import subprocess
import sys
import tempfile

HEAD = ('<!doctype html><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="script-src \'none\'; object-src \'none\'">'
        '<meta name="referrer" content="no-referrer">')


def page(raw):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    body = msg.get_body(preferencelist=("html", "plain"))
    if body is None:
        return HEAD + "<p>Mailen har ingen tekst.</p>"
    text = body.get_content()
    if body.get_content_type() != "text/html":
        return HEAD + "<pre style='white-space: pre-wrap'>%s</pre>" % html.escape(text)
    inline = {}
    for part in msg.walk():
        cid = part.get("Content-ID")
        if cid and part.get_content_maintype() == "image":
            data = base64.b64encode(part.get_payload(decode=True) or b"").decode()
            inline[cid.strip().strip("<>")] = "data:%s;base64,%s" % (part.get_content_type(), data)
    text = re.sub(r"cid:([^\"'\s)>]+)", lambda m: inline.get(m.group(1), m.group(0)), text)
    return HEAD + text


def main():
    base = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir(), "aerc-mail")
    os.makedirs(base, mode=0o700, exist_ok=True)
    fd, path = tempfile.mkstemp(suffix=".html", dir=base)
    with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as f:
        f.write(page(sys.stdin.buffer.read()))
    subprocess.Popen(["xdg-open", path], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
