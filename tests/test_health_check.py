"""Roll-call health check, exercised in a real headless Chromium.

The page is served from one local origin and every site's data-url is pointed
at a second local origin (cross-origin, like the real sites), whose paths act
out each case the check has to tell apart:

  ok-cors      200 with Access-Control-Allow-Origin  -> live
  err-cors     500 with Access-Control-Allow-Origin  -> down (status readable)
  missing-cors 404 with Access-Control-Allow-Origin  -> down (status readable)
  ok-nocors    200 without CORS headers              -> unknown (status unreadable)
  err-nocors   500 without CORS headers              -> unknown, never live
  refused      nothing listening on the port         -> unknown, never an outage
  hang         no reply until the 8 s abort          -> unknown, never an outage
"""
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
from functools import partial
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROMIUM = next((shutil.which(b) for b in ('chromium', 'chromium-browser', 'google-chrome') if shutil.which(b)), None)

# one scenario per project, in page order (10 projects)
SCENARIOS = ['ok-cors', 'err-cors', 'missing-cors', 'ok-nocors', 'err-nocors',
             'refused', 'hang', 'ok-cors', 'err-nocors', 'refused']
EXPECT = {'ok-cors': 'up', 'err-cors': 'down', 'missing-cors': 'down', 'ok-nocors': 'unknown',
          'err-nocors': 'unknown', 'refused': 'unknown', 'hang': 'unknown'}


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


class SiteHandler(Quiet):
    def do_GET(self):
        name = self.path.strip('/').split('?')[0]
        if name == 'hang':
            threading.Event().wait(12)  # longer than the page's 8 s abort
            return
        status = {'ok-cors': 200, 'err-cors': 500, 'missing-cors': 404,
                  'ok-nocors': 200, 'err-nocors': 500}.get(name, 404)
        self.send_response(status)
        if name.endswith('-cors') and not name.endswith('nocors'):
            self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', '2')
        self.end_headers()
        self.wfile.write(b'hi')


def serve(handler):
    srv = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def closed_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


class StateParser(HTMLParser):
    """Collect roll-call items and per-project state/caption after the page ran."""

    def __init__(self):
        super().__init__()
        self.roll, self.states, self.caps, self.text = [], [], [], {}
        self._cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'li' and 'data-k' in a:
            self.roll.append({'k': a['data-k'], 'cls': (a.get('class') or '').split(), 'span': ''})
            self._cur = ('roll', self.roll[-1])
        elif a.get('data-f') == 'state':
            self.states.append({'cls': (a.get('class') or '').split(), 'text': ''})
            self._cur = ('state', self.states[-1])
        elif a.get('data-f') == 'ms':
            self.caps.append({'text': ''})
            self._cur = ('cap', self.caps[-1])
        elif a.get('id') in ('status', 'upc', 'pulseText'):
            self.text[a['id']] = ''
            self._cur = ('id', a['id'])

    def handle_endtag(self, tag):
        if self._cur and self._cur[0] != 'roll' and tag in ('span', 'b', 'p', 'div', 'dd'):
            self._cur = None
        elif self._cur and self._cur[0] == 'roll' and tag == 'li':
            self._cur = None

    def handle_data(self, data):
        if not self._cur:
            return
        kind, ref = self._cur
        if kind == 'roll':
            ref['span'] += data
        elif kind == 'id':
            self.text[ref] += data
        else:
            ref['text'] += data


@unittest.skipUnless(CHROMIUM, 'chromium not available')
class HealthCheckBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='live-sites-health-'))
        sites = serve(SiteHandler)
        refused = closed_port()
        base = f'http://127.0.0.1:{sites.server_address[1]}/'
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        urls = iter(SCENARIOS)

        def swap(m):
            s = next(urls)
            url = f'http://127.0.0.1:{refused}/' if s == 'refused' else base + s
            return f'data-url="{url}"'

        html, n = re.subn(r'data-url="[^"]*"', swap, html)
        assert n == len(SCENARIOS), n
        (cls.tmp / 'index.html').write_text(html, encoding='utf-8')
        page = serve(partial(Quiet, directory=str(cls.tmp)))
        cls.servers = [sites, page]
        out = subprocess.run(
            [CHROMIUM, '--headless', '--no-sandbox', '--disable-gpu', '--no-first-run',
             f'--user-data-dir={cls.tmp / "profile"}',
             # resolve external hosts (fonts, GitHub API) to nowhere so only local servers answer
             '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
             '--virtual-time-budget=20000', '--dump-dom',
             f'http://127.0.0.1:{page.server_address[1]}/index.html'],
            capture_output=True, text=True, timeout=120)
        if out.returncode != 0:
            raise RuntimeError(f'Chromium exited {out.returncode}: {out.stderr[-2000:]}')
        cls.dom = out.stdout
        cls.parsed = StateParser()
        cls.parsed.feed(cls.dom)

    @classmethod
    def tearDownClass(cls):
        for s in cls.servers:
            s.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_dom_was_dumped(self):
        self.assertEqual(len(self.parsed.roll), len(SCENARIOS))
        self.assertEqual(len(self.parsed.states), len(SCENARIOS))

    def test_each_case_is_classified_by_what_the_browser_can_actually_see(self):
        for scen, li, st, cap in zip(SCENARIOS, self.parsed.roll, self.parsed.states, self.parsed.caps):
            want = EXPECT[scen]
            with self.subTest(scenario=scen, site=li['k']):
                self.assertIn(want, li['cls'])
                self.assertIn(want, st['cls'])
                for other in {'up', 'down', 'unknown'} - {want}:
                    self.assertNotIn(other, li['cls'])
                    self.assertNotIn(other, st['cls'])
                if want == 'up':
                    self.assertRegex(st['text'], r'^Live, \d+ ms$')
                    self.assertRegex(cap['text'], r'^Live · \d+ ms$')
                else:
                    self.assertNotIn('Live', st['text'])
                    self.assertNotIn('Live', cap['text'])
                if want == 'unknown':
                    # an unreadable result is neither an answer nor an outage
                    self.assertNotIn('Not answering', st['text'])
                    self.assertNotIn('no answer', li['span'])
                    self.assertIn('unknown', st['text'].lower())
                if want == 'down':
                    code = {'err-cors': '500', 'missing-cors': '404'}[scen]
                    self.assertIn(code, st['text'])

    def test_counters_only_count_confirmed_live_sites(self):
        live = SCENARIOS.count('ok-cors')
        unknown = sum(EXPECT[s] == 'unknown' for s in SCENARIOS)
        self.assertEqual(self.parsed.text['upc'].strip(), str(live))
        self.assertIn(f'{live} of {len(SCENARIOS)} answering', self.parsed.text['status'])
        self.assertIn(f'{unknown} unknown', self.parsed.text['status'])


if __name__ == '__main__':
    unittest.main()
