"""Keep the standalone reader and the public maker in sync."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build


class ReaderTests(unittest.TestCase):
    def test_maker_matches_offline_skill(self):
        template = (ROOT / "assets/reader.html").read_text(encoding="utf8")
        maker = json.loads((ROOT / "docs/reader.json").read_text(encoding="utf8"))
        self.assertEqual(maker, template)
        self.assertIn('id="downloadLetter"', template)
        self.assertIn('id="listen"', template)
        self.assertIn('class="noteIcon"', template)
        self.assertNotIn("script.google.com", template)
        self.assertNotIn("mailto:", template)
        self.assertNotIn('id="postConsent"', template)

    def test_signup_requires_explicit_opt_in(self):
        sample = ROOT / "references/example.json"
        for registration in (False, True):
            code, _ = build.compile_book(sample, registration=registration)
            self.assertEqual('name="letter-registration" content="self"' in code, registration)
            self.assertEqual("frame-src 'self'" in code, registration)
            self.assertIn("form-action 'none'", code)
            self.assertIn("event.origin!==registerOrigin", code)
            self.assertIn("event.source!==registerPanel.contentWindow", code)
            self.assertNotIn("/api/admin", code)
