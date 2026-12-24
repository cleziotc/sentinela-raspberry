"""Escuta pelo navegador, sem abrir dispositivos de áudio ou receptores."""
from test_sessions import login
import http.client
import json
import threading
import unittest
from pathlib import Path

import numpy as np

import monitor
import radio


class Audio(unittest.TestCase):
    def setUp(self):
        self.app = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()), lambda _: None, True)
        self.c, self.other = self.app.channels
        self.feed = self.c.audio
        self.addCleanup(self.feed.stop)
        self.raw = radio.synthetic()

    def test_continuity_and_measurements(self):
        expected = radio.inspect(self.raw)
        self.assertEqual(radio.inspect(self.raw, self.feed), expected)
        self.assertIsNone(self.feed.source)
        a, b = self.feed.subscribe(), self.feed.subscribe()
        packets = []
        for _ in range(4):
            self.assertEqual(radio.inspect(self.raw, self.feed), expected)
            packet = a.get(timeout=2)
            self.assertEqual(len(packet), 16000)
            self.assertEqual(packet, b.get(timeout=2))
            packets.append(packet)
        x = np.frombuffer(b''.join(packets), '<i2')/32768
        self.assertEqual(len(x), 32000)
        self.assertLess(np.max(abs(np.diff(x[100:]))), .1)
        spectrum = abs(np.fft.rfft(x))/16000
        self.assertEqual(np.argmax(spectrum), 1000)
        self.assertAlmostEqual(spectrum[1000], .5/np.hypot(1, 2*np.pi*1000*75e-6), delta=.01)
        self.assertLess(spectrum[13000], .001)  # piloto de 19 kHz rebatido em 32 kHz
        self.feed.unsubscribe(a)
        self.assertIsNotNone(self.feed.source)
        self.feed.unsubscribe(b)
        self.assertIsNone(self.feed.source)

    def test_slow_listener(self):
        slow, fast, b, c = [self.feed.subscribe() for _ in range(4)]
        self.assertIsNone(self.feed.subscribe())
        for q in (b, c):
            self.feed.unsubscribe(q)
        for _ in range(6):
            radio.inspect(self.raw, self.feed)
            self.assertEqual(len(fast.get(timeout=2)), 16000)
        self.assertIsNone(slow.get(timeout=2))
        self.assertEqual(self.feed.listeners, {fast})

    def test_retune(self):
        old = self.feed.subscribe()
        rf = [monitor.receiver(p) for p in self.app.rows]
        rf[0]['mhz'] = 97.1
        self.app.receivers(rf)
        self.assertIsNone(old.get(timeout=1))
        self.assertIsNot(self.c.audio, self.feed)
        self.assertIsNone(self.c.m)
        self.assertIsNone(self.feed.source)

    def server(self, password='test', display=False):
        panel = monitor.handler(self.app, password, display=display)
        server = monitor.ThreadingHTTPServer(('127.0.0.1', 0), panel)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(server.shutdown)

        self.headers = login(server.server_address,password) if password and not display else {}
        self.headers['X-FM-Panel']='1'
        saved = self.headers
        def get(url='/api/audio/1', headers=None):
            conn = http.client.HTTPConnection(*server.server_address, timeout=3)
            self.addCleanup(conn.close)
            conn.request('GET', url, headers=saved if headers is None else headers)
            res = conn.getresponse()
            self.addCleanup(res.close)
            return res
        return get

    def test_access(self):
        request = self.server()
        self.assertEqual(request(headers={}).status, 401)
        self.assertEqual(request(headers={'Cookie': self.headers['Cookie']}).status, 403)
        self.assertEqual(request('/api/audio/3').status, 404)
        self.assertEqual(request().status, 503)
        self.assertTrue(json.load(request('/state'))['can_listen'])
        for get in [self.server('', True), self.server('test', True), self.server('')]:
            self.assertNotIn('can_listen', json.load(get('/state')))
            self.assertEqual(get().status, 404)
        self.app.live = False
        self.assertEqual(self.server()().status, 404)

    def test_http_and_fault(self):
        self.c.update(radio.inspect(self.raw))
        get = self.server()
        res = get()
        self.assertEqual(res.status, 200)
        self.assertIn('no-store', res.getheader('Cache-Control'))
        self.assertEqual(get('/api/audio/2').status, 503)
        self.assertIsNone(self.other.audio.source)
        self.c.update(radio.inspect(self.raw, self.feed))
        self.assertEqual(len(res.read(16000)), 16000)
        self.assertEqual(get('/state').status, 200)
        self.c.fault('USB')
        self.assertEqual(res.read(), b'')
        self.assertIsNone(self.feed.source)
        self.assertEqual(get().status, 503)
