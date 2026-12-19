import unittest
from datetime import datetime
from pathlib import Path

from test_cool_tech import IndexParser

ROOT = Path(__file__).resolve().parents[1]


def parse():
    parser = IndexParser()
    parser.feed((ROOT / 'index.html').read_text(encoding='utf-8'))
    return parser


class ProjectsTest(unittest.TestCase):
    def test_projects_are_unique_and_carry_no_thumbnails(self):
        parser = parse()
        keys = [p['data-k'] for p in parser.projects]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(parser.roll, [])  # the loader roll call is gone; status lives on each project
        self.assertEqual([i for i in parser.images if i and i.startswith('shots/')], [])

    def test_page_opens_without_a_loader(self):
        page = (ROOT / 'index.html').read_text(encoding='utf-8')
        for gone in ('id="intro"', 'id="enter"', 'Open the index', 'class="locked"'):
            self.assertNotIn(gone, page)

    def test_social_preview_image_exists(self):
        self.assertTrue((ROOT / 'shots' / 'kosmos.jpg').is_file())

    def test_project_data_attrs_valid(self):
        for p in parse().projects:
            self.assertTrue(p['data-url'].startswith('https://'), p['data-k'])
            datetime.fromisoformat(p['data-push'])  # raises if not ISO-8601


if __name__ == '__main__':
    unittest.main()
