#!/usr/bin/env python3
"""Tests for aerc's helper scripts: python3 tests/aerc-test.py"""
import configparser
import importlib.util
import os
import re
import sys
import unittest
from email.message import EmailMessage

sys.dont_write_bytecode = True
AERC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../aerc/.config/aerc")


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), os.path.join(AERC, "scripts", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read(name):
    with open(os.path.join(AERC, name), encoding="utf-8") as f:
        return f.read()


class Start(unittest.TestCase):
    s = load("start")

    def test_folders_by_purpose_in_any_language(self):
        danish = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasChildren \\Noselect) "/" "[Gmail]"',
                  b'(\\All \\HasNoChildren) "/" "[Gmail]/Alle mails"', b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Papirkurv"',
                  b'(\\Flagged) "/" "[Gmail]/F&APg-lger"', b'(\\HasNoChildren) "/" "Rejser"', None]
        self.assertEqual(self.s.folder_map(danish), "Arkiv = [Gmail]/Alle mails\nPapirkurv = [Gmail]/Papirkurv\n"
                                                    "Stjerner = [Gmail]/Følger\n")
        self.assertEqual(self.s.folder_map([b'(\\All) "/" "[Gmail]/All Mail"']), "Arkiv = [Gmail]/All Mail\n")

    def test_names(self):
        self.assertEqual(self.s.decode("K&APg-b &- salg"), "Køb & salg")

    def test_the_names_the_config_uses_exist(self):
        names = set(self.s.NAMES.values())
        conf = configparser.ConfigParser(interpolation=None)
        conf.read_string(read("accounts.conf"))
        acct = conf["Gmail"]
        used = {acct["archive"], acct["postpone"], *acct["folders-sort"].split(",")} - {"INBOX"}
        binds = read("binds.conf")
        used |= set(re.findall(r":move (\w+)<Enter>", binds)) | set(re.findall(r"folder=(\w+)\]", binds))
        self.assertLessEqual(used, names)

    def test_no_password_in_the_tracked_account(self):
        for url in re.findall(r"^\s*(?:source|outgoing)\s*=\s*(\S+)", read("accounts.conf"), re.M):
            self.assertNotIn(":", url.split("://")[1].split("@")[0])


class ToBrowser(unittest.TestCase):
    b = load("to-browser")

    def test_html_with_a_picture_inside(self):
        m = EmailMessage()
        m.set_content("kun tekst")
        m.add_alternative('<p>Æble</p><img src="cid:logo@x">', subtype="html")
        m.get_payload()[1].add_related(b"PNG", "image", "png", cid="<logo@x>")
        page = self.b.page(m.as_bytes())
        self.assertIn("<p>Æble</p>", page)
        self.assertIn('src="data:image/png;base64,UE5H"', page)
        self.assertIn("script-src 'none'", page)

    def test_text_is_shown_as_text(self):
        m = EmailMessage()
        m.set_content("1 < 2 <b>")
        self.assertIn("1 &lt; 2 &lt;b&gt;", self.b.page(m.as_bytes()))


if __name__ == "__main__":
    unittest.main()
