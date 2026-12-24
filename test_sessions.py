"""Ciclo de sessão com o servidor real e relógio controlado."""
import http.client
import json
from pathlib import Path
import re
import threading
import unittest
from unittest.mock import patch

import monitor
import radio


def call(addr, path, headers=None, body=None):
    conn = http.client.HTTPConnection(*addr, timeout=5)
    try:
        conn.request('GET' if body is None else 'POST', path,
                     json.dumps(body) if body is not None else None, headers or {})
        res = conn.getresponse()
        return res.status, dict(res.getheaders()), res.read()
    finally:
        conn.close()


def login(addr, password, name='fm', expect=200):
    status, headers, _ = call(addr, '/login', {'X-FM-Panel':'1'},
                              {'name':name,'password':password})
    if status != expect:
        raise AssertionError(f'Login HTTP {status}, esperado {expect}')
    if status != 200:
        return {}
    cookie = headers['Set-Cookie'].split(';')[0]
    status, _, body = call(addr,'/',{'Cookie':cookie})
    page = re.search(rb'data-page="([a-zA-Z0-9_-]+)"',body)
    if status != 200 or not page:
        raise AssertionError('Página de sessão ausente')
    return {'Cookie':cookie, 'X-FM-Session':page[1].decode()}


class Sessions(unittest.TestCase):
    def setUp(self):
        rows = json.loads(Path('tests/dupla.json').read_text())
        self.app = monitor.Monitor(rows, lambda _: None, True)
        self.panel = monitor.handler(self.app, 'normal')
        s = monitor.ThreadingHTTPServer(('127.0.0.1',0),self.panel)
        self.addr = s.server_address
        threading.Thread(target=s.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)

    def signed(self):
        return dict(login(self.addr,'normal'), **{'X-FM-Panel':'1'})

    def test_redirect_login_and_protected_pages(self):
        for path in monitor.WEB_PAGES:
            status, headers, _ = call(self.addr,path)
            self.assertEqual((status,headers.get('Location')),(303,'/login'))
        status, headers, page = call(self.addr,'/login')
        self.assertEqual(status,200)
        self.assertIn(b'id="signin"',page)
        self.assertNotIn(b'id="receivers"',page)
        self.assertNotIn(b'id="logout"',page)
        self.assertIn('no-store',headers['Cache-Control'])
        status, headers, _ = call(self.addr,'/state',{'Authorization':'Basic Zm06bm9ybWFs'})
        self.assertEqual(status,401)
        self.assertNotIn('WWW-Authenticate',headers)
        self.assertEqual(call(self.addr,'/login',body={'name':'fm','password':'normal'})[0],403)
        login(self.addr,'errada',expect=401)
        h = self.signed()
        for path in monitor.WEB_PAGES:
            status, headers, page = call(self.addr,path,h)
            self.assertEqual(status,200)
            self.assertIn(b'id="logout"',page)
            self.assertNotIn(b'id="signin"',page)
            self.assertNotIn(h['Cookie'].split('=')[1].encode(),page)
        self.assertEqual(call(self.addr,'/login',h)[0],303)

    def test_idle_server_and_activity(self):
        with patch('monitor.time.monotonic',return_value=1000) as clock:
            h = self.signed()
            self.assertEqual(call(self.addr,'/state',h)[1]['X-FM-Remaining'],'900000')
            clock.return_value += 899
            self.assertEqual(call(self.addr,'/state',h)[1]['X-FM-Remaining'],'1000')
            self.assertEqual(call(self.addr,'/session/activity',h,{})[0],200)
            clock.return_value += 899
            for path in ('/state','/settings','/logs','/analiticos','/state'):
                self.assertEqual(call(self.addr,path,h)[1]['X-FM-Remaining'],'1000')
            clock.return_value += 1
            self.assertEqual(call(self.addr,'/session/activity',h,{})[0],401)
            self.assertEqual(call(self.addr,'/state',h)[0],401)
            self.assertEqual(call(self.addr,'/limits',h,[])[0],401)
            self.assertEqual(call(self.addr,'/',h)[0],303)

    def test_logout_rotation_and_cookie(self):
        h = self.signed()
        other = self.signed()
        status, headers, _ = call(self.addr,'/login',h,dict(name='fm',password='normal'))
        self.assertEqual(status,200)
        self.assertIn('HttpOnly',headers['Set-Cookie'])
        self.assertIn('SameSite=Strict',headers['Set-Cookie'])
        self.assertNotIn(h['Cookie'],headers['Set-Cookie'])
        self.assertEqual(call(self.addr,'/state',h)[0],401)
        stale = dict(h,Cookie=other['Cookie'])
        self.assertEqual(call(self.addr,'/logout',stale,{})[0],403)
        self.assertEqual(call(self.addr,'/limits',stale,[])[0],403)
        self.assertEqual(call(self.addr,'/logout',{'Cookie':other['Cookie']},{})[0],403)
        self.assertEqual(call(self.addr,'/state',other)[0],200)
        status, headers, _ = call(self.addr,'/logout',other,{})
        self.assertEqual(status,200)
        self.assertIn('Max-Age=0',headers['Set-Cookie'])
        self.assertEqual(call(self.addr,'/state',other)[0],401)
        self.assertEqual(call(self.addr,'/state',{'Cookie':other['Cookie']})[0],401)

    def test_audio_expiry(self):
        c = self.app.channels[0]
        self.addCleanup(c.audio.stop)
        raw = radio.synthetic()
        c.update(radio.inspect(raw))
        conn = http.client.HTTPConnection(*self.addr,timeout=3)
        self.addCleanup(conn.close)
        with patch('monitor.time.monotonic',return_value=1000) as clock:
            h = self.signed()
            conn.request('GET','/api/audio/1',headers=h)
            res = conn.getresponse()
            self.addCleanup(res.close)
            radio.inspect(raw,c.audio)
            self.assertEqual(len(res.read(16000)),16000)
            clock.return_value += 901
            radio.inspect(raw,c.audio)
            self.assertEqual(res.read(),b'')
            self.assertEqual(call(self.addr,'/state',h)[0],401)
