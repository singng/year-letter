"""Run from the repository root with python -m unittest discover -s tests."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import artwork
import build


class IllustrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.src = Path(temp.name) / 'draft.json'
        self.art = self.src.parent / 'art'
        self.ref = ROOT / 'references'
        shutil.copytree(self.ref / 'art', self.art)
        self.doc = json.loads((self.ref / 'example.json').read_text(encoding='utf8'))

    def compile(self):
        self.src.write_text(json.dumps(self.doc), encoding='utf8')
        return build.compile_book(self.src)

    def test_book_is_fully_illustrated(self):
        self.doc['private'] = 'personal-detail-not-in-public-book'
        code, count = self.compile()
        self.assertEqual(count, 7)
        self.assertEqual(code.count('data:image/webp;base64,'), count + 1)
        self.assertNotIn('personal-detail-not-in-public-book', code)
        self.assertNotIn('landscape(', code)
        self.assertEqual(json.loads((ROOT/'docs/reader.json').read_text(encoding='utf8')),
                         (ROOT/'assets/reader.html').read_text(encoding='utf8'))

    def test_missing_cover_and_page_do_not_fall_back(self):
        self.doc.pop('cover')
        self.doc['ending'].pop('art')
        with self.assertRaisesRegex(ValueError, r'(?s)RETRY_ART.*cover.*ending'):
            self.compile()

    def test_corrupt_duplicate_tiny_and_flat(self):
        (self.art/'opening.webp').write_bytes(b'corrupt')
        shutil.copyfile(self.art/'cover.webp', self.art/'story-01.webp')
        Image.new('RGB',(120,180)).save(self.art/'story-02.webp')
        Image.new('RGB',(900,1600),'orange').save(self.art/'ending.webp')
        with self.assertRaisesRegex(ValueError, r'(?s)opening.*story-01.*same illustration.*story-02.*portrait.*ending.*warm light'):
            self.compile()

    def test_retry_only_missing_slot_with_transient_failure(self):
        (self.art/'future.webp').unlink()
        attempts = []
        def host(slot, out, issue):
            attempts.append(slot)
            if len(attempts) == 1:
                raise TimeoutError('interrupted')
            shutil.copyfile(self.ref/'art'/out.name, out)
        self.assertEqual(len(artwork.collect(self.doc,self.src,host)), 8)
        self.assertEqual(attempts, ['future','future'])

    def test_persistent_failure_stops(self):
        (self.art/'summary.webp').unlink()
        calls = []
        with self.assertRaisesRegex(ValueError, 'summary'):
            artwork.collect(self.doc,self.src,lambda slot,*args:calls.append(slot))
        self.assertEqual(calls,['summary']*3)

    def test_external_paths_refused(self):
        self.doc['cover'] = '../outside.webp'
        self.doc['future']['art'] = 'https://example.invalid/a.png'
        with self.assertRaisesRegex(ValueError, '(?s)cover.*future'):
            self.compile()
