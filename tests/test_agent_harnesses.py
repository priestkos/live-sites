import unittest
from pathlib import Path

from test_cool_tech import IndexParser


class AgentHarnessesIndexTest(unittest.TestCase):
    def test_harness_site_is_in_project_roll_call_and_footer(self):
        root = Path(__file__).resolve().parents[1]
        parser = IndexParser()
        parser.feed((root / 'index.html').read_text(encoding='utf-8'))
        key = 'best-of-agent-harnesses-site'
        url = 'https://priestkos.github.io/best-of-agent-harnesses-site/'
        projects = [project for project in parser.projects if project.get('data-k') == key]
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0].get('data-url'), url)
        self.assertEqual(parser.roll.count(key), 1)
        self.assertGreaterEqual(parser.links.count(url), 2)
        self.assertIn('https://github.com/priestkos/best-of-agent-harnesses-site', parser.links)
        self.assertIn(f'shots/{key}.jpg', parser.images)
        self.assertTrue((root / 'shots' / f'{key}.jpg').is_file())
        self.assertEqual(len(parser.projects), 10)


if __name__ == '__main__':
    unittest.main()
