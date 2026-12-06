import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
class LocalFontTest(unittest.TestCase):
    def test_index_uses_local_fonts(self):
        page=(ROOT/'index.html').read_text()
        self.assertFalse(any(host in page for host in ('fonts.'+'googleapis.com','fonts.'+'gstatic.com')))
        self.assertIn('href="assets/fonts/fonts.css"',page)
