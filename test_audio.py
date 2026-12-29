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


    def test_frame_clock_and_fallback(self):
        self.c.update(radio.inspect(self.raw))
        get = self.server()
        response = get(headers={**self.headers,'X-FM-Audio':'FM41'})
        self.assertEqual(response.getheader('X-FM-Audio'),'FM41')
        mono = self.feed.subscribe()
        for serial,mode in enumerate(['normal','mono','normal','noise'],1):
            readings = radio.inspect(radio.synthetic(mode), self.feed)
            self.c.acquisition.received(1,self.feed)
            self.c.update(readings)
            data = response.read(32188)
            magic,lock,n,*values = radio.FRAME.unpack_from(data)
            self.assertEqual((magic,n),(b'FM41',serial))
            self.assertEqual(self.c.m['serial'],n)
            self.assertEqual(data[188:16188],mono.get(timeout=2))
            if mode=='normal':
                self.assertEqual(lock & 1022,1022)  # primeira janela pode estar readquirindo
                view=self.app.modulation_view(1)
                a=np.array(values[:40]).reshape(10,4)
                np.testing.assert_allclose(a,view['frames'][-1][1],atol=.001)
                self.assertAlmostEqual(a[:,2].max(),view['current']['positive'],delta=.051)
                self.assertAlmostEqual(a[:,3].min(),view['current']['negative'],delta=.051)
            else:
                self.assertEqual(lock,0)
                self.assertFalse(any(data[16188:]))
        self.c.fault('Perda de leitura')
        self.assertEqual(response.read(),b'')
        self.assertFalse(self.c.mod.frames)

    def test_stereo_separation_phase_and_loss(self):
        t=np.arange(radio.BLOCK)/radio.FS
        for hz,left,us in [(19000,True,75),(19000,False,50),(19002,True,50),(19017,True,75)]:
            phase=2*np.pi*hz*t+.71
            tone=.25*np.sin(2*np.pi*1000*t)
            mpx=tone+.09*np.sin(phase)+(1 if left else -1)*tone*np.sin(2*phase)
            z=.65*np.exp(2j*np.pi*((radio.RATE+1200)*t+75000*np.cumsum(mpx)/radio.FS))
            raw=np.rint(127.5*(1+z.astype('complex64').view('f'))).astype('u1').tobytes()
            self.feed.us=us
            q=self.feed.subscribe(sync=True)
            radio.inspect(raw,self.feed)
            data=q.get(timeout=2)
            self.feed.unsubscribe(q)
            lock=radio.FRAME.unpack_from(data)[1]
            mid,side=np.frombuffer(data[188:],'<i2').astype(float).reshape(2,-1)[:,500:]
            if hz==19017:
                self.assertEqual(lock,0)
                self.assertEqual(np.max(abs(side)),0)
            else:
                self.assertEqual(lock,1023)
                levels=radio.stereo_analysis(data)['peaks']
                self.assertGreater(levels[0 if left else 1],levels[1 if left else 0])
                a,b=mid+side,mid-side
                if not left:
                    a,b=b,a
                self.assertGreater(20*np.log10(np.linalg.norm(a)/np.linalg.norm(b)),27)

    def test_analyzer_without_listener(self):
        import time
        self.assertIsNone(self.feed.request_levels())
        self.assertFalse(self.feed.listeners)
        radio.inspect(self.raw,self.feed)
        for _ in range(100):
            if self.feed.request_levels():
                break
            time.sleep(.01)
        lr=self.feed.request_levels()
        self.assertEqual(len(lr),2)
        self.assertAlmostEqual(lr[0],lr[1],delta=.3)
        self.assertLess(lr[0],0)
        self.assertFalse(self.feed.listeners)
        q=self.feed.subscribe(sync=True)
        radio.inspect(radio.synthetic('mono'),self.feed)
        self.assertIsNone(radio.stereo_peaks(q.get(timeout=2)))
        self.assertIsNone(self.feed.request_levels())

    def test_stereo_instruments(self):
        import base64
        def analyze(left,right,mask=1023):
            mid=(left+right)*.5
            side=(left-right)*.5
            raw=np.rint(np.stack((mid,side))*32768).astype('<i2').tobytes()
            return radio.stereo_analysis(radio.FRAME.pack(b'FM41',mask,9,*([0]*45))+raw)
        a=.5*np.sin(np.arange(8000)*np.pi/16)
        same=analyze(a,a)
        self.assertEqual(same['rho'],1)
        self.assertEqual(same['mono'],0)
        self.assertEqual(same['peaks'][:3],[-6,-6,-6])
        self.assertEqual(same['balance'],0)
        self.assertEqual(len(base64.b64decode(same['wave'])),200)
        self.assertEqual(len(base64.b64decode(same['scope'])),1920)
        inv=analyze(a,-a)
        self.assertEqual(inv['rho'],-1)
        self.assertEqual(inv['mono'],-120)
        self.assertEqual(inv['peaks'][3],-6)
        quad=analyze(a,np.roll(a,8))
        self.assertAlmostEqual(quad['rho'],0,places=3)
        self.assertEqual(quad['mono'],-3)
        self.assertEqual(analyze(a,.5*a)['balance'],-6)
        self.assertEqual(analyze(.5*a,a)['balance'],6)
        self.assertIsNone(analyze(a,0*a)['rho'])
        self.assertIsNone(analyze(a*.0001,a*.0001)['mono'])
        self.assertEqual(analyze(a,a,1022),dict(serial=9,locked=False))

    def test_stereo_shared_and_reset(self):
        self.assertIsNone(self.feed.request_stereo(0))
        q=self.feed.subscribe(sync=True)
        radio.inspect(self.raw,self.feed)
        q.get(timeout=2)
        snap=self.feed.request_stereo(0)
        self.assertTrue(snap['rows'][0]['locked'])
        self.assertFalse(self.feed.request_stereo(snap['last'])['rows'])
        self.assertEqual(len(self.feed.listeners),1)
        radio.inspect(radio.synthetic('mono'),self.feed)
        q.get(timeout=2)
        new=self.feed.request_stereo(snap['last'])
        self.assertEqual(len(new['rows']),1)
        self.assertFalse(new['rows'][0]['locked'])
        self.assertNotIn('scope',new['rows'][0])
        self.feed.us=50
        self.assertIsNone(self.feed.request_stereo(0))
        self.feed.stop()
        self.assertFalse(self.feed.stereo_rows)

    def test_stereo_dropout_inside_block(self):
        t=np.arange(radio.RATE//4)/radio.RATE
        x=.09*np.sin(2*np.pi*19000*t)
        x[4*6400:6*6400]=0
        stereo=radio.Stereo()
        mask,pcm=stereo.side(x,75,True)
        self.assertEqual(mask & 0b110000,0)
        self.assertTrue(mask & 1)
        self.assertTrue(mask & 512)
        self.assertFalse(any(pcm[6400:9600]))
        self.assertEqual(stereo.side(x,75,False),(0,bytes(16000)))

    def test_stereo_exception_preserves_mono(self):
        from unittest.mock import patch
        mono=self.feed.subscribe()
        stream=self.feed.subscribe(sync=True)
        with patch.object(radio.Stereo,'frame',side_effect=ValueError('teste')):
            radio.inspect(self.raw,self.feed)
            first=stream.get(timeout=2)
            self.assertEqual(radio.FRAME.unpack_from(first)[1],0)
            self.assertTrue(np.isnan(radio.FRAME.unpack_from(first)[5]))
            self.assertEqual(first[188:16188],mono.get(timeout=2))
            self.assertFalse(any(first[16188:]))
        radio.inspect(self.raw,self.feed)
        self.assertEqual(radio.FRAME.unpack_from(stream.get(timeout=2))[1],1023)
