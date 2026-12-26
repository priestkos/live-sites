"""Per-project health check, exercised in a real headless Chromium.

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
import os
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
CHROMIUM = os.environ.get("CHROME_PATH") or next((shutil.which(b) for b in ('chromium', 'chromium-browser', 'google-chrome') if shutil.which(b)), None)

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
        if name.endswith('-cors'):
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
    """Collect per-project state after the page ran."""

    def __init__(self):
        super().__init__()
        self.states = []
        self._cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('data-f') == 'state':
            self.states.append({'cls': (a.get('class') or '').split(), 'text': ''})
            self._cur = self.states[-1]

    def handle_endtag(self, tag):
        if self._cur and tag in ('span', 'b', 'p', 'div', 'dd'):
            self._cur = None

    def handle_data(self, data):
        if self._cur:
            self._cur['text'] += data


@unittest.skipUnless(CHROMIUM, 'chromium not available')
class HealthCheckBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='live-sites-health-'))
        sites = serve(SiteHandler)
        refused = closed_port()
        base = f'http://127.0.0.1:{sites.server_address[1]}/'
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        # Use the real project markup once per response, regardless of listing size.
        article = re.compile(r'<article class="project".*?</article>', re.S)
        template = article.search(html).group()
        cases = []
        for name in EXPECT:
            url = f'http://127.0.0.1:{refused}/' if name == 'refused' else base + name
            case = re.sub(r'data-url="[^"]*"', f'data-url="{url}"', template)
            cases.append(re.sub(r' id="[^"]*"', f' id="{name}"', case, count=1))
        html = article.sub('', html).replace('</main>', ''.join(cases) + '</main>')
        html = html.replace('https://api.github.com/', base)
        (cls.tmp / 'index.html').write_text(html, encoding='utf-8')
        page = serve(partial(Quiet, directory=str(cls.tmp)))
        cls.servers = [sites, page]
        out = subprocess.run(
            [CHROMIUM, '--headless', '--disable-background-networking', '--no-proxy-server', '--disable-gpu', '--no-first-run',
             f'--user-data-dir={cls.tmp / "profile"}',
             # resolve external hosts (fonts, GitHub API) to nowhere so only local servers answer
             '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
             '--virtual-time-budget=20000', '--dump-dom',
             f'http://127.0.0.1:{page.server_address[1]}/index.html'],
            capture_output=True, encoding="utf-8", timeout=120)
        if out.returncode != 0:
            raise RuntimeError(f'Chromium exited {out.returncode}: {out.stderr[-2000:]}')
        cls.dom = out.stdout
        cls.parsed = StateParser()
        cls.parsed.feed(cls.dom)

    @classmethod
    def tearDownClass(cls):
        for s in cls.servers:
            s.shutdown()
            s.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_dom_was_dumped(self):
        self.assertEqual(len(self.parsed.states), len(EXPECT))

    def test_each_case_is_classified_by_what_the_browser_can_actually_see(self):
        for scen, st in zip(EXPECT, self.parsed.states):
            want = EXPECT[scen]
            with self.subTest(scenario=scen):
                self.assertIn(want, st['cls'])
                for other in {'up', 'down', 'unknown'} - {want}:
                    self.assertNotIn(other, st['cls'])
                if want == 'up':
                    self.assertRegex(st['text'], r'^Live, \d+ ms$')
                else:
                    self.assertNotIn('Live', st['text'])
                if want == 'unknown':
                    # an unreadable result is neither an answer nor an outage
                    self.assertNotIn('Not answering', st['text'])
                    self.assertIn('unknown', st['text'].lower())
                if want == 'down':
                    code = {'err-cors': '500', 'missing-cors': '404'}[scen]
                    self.assertIn(code, st['text'])

    def test_only_confirmed_sites_read_live(self):
        live = sum(st['text'].startswith('Live, ') for st in self.parsed.states)
        self.assertEqual(live, list(EXPECT.values()).count('up'))


if __name__ == '__main__':
    unittest.main()
