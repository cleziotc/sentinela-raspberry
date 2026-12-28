"""Áudio de incidentes com relógio de amostras, sem dongles ou rede externa."""
import copy
import ctypes
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave

import appliance
import monitor
import radio
from test_sessions import call,login


class Clips(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.rows = json.loads(Path('tests/dupla.json').read_text())
        self.h = appliance.History(self.dir/'history.db')
        self.received = []
        self.app = monitor.Monitor(self.rows,self.received.append,True,self.dir/'local.json',self.h)
        self.c = self.app.channels[0]
        self.store = self.app.clips
        self.store.scan()

    def enable(self,**kw):
        rules = copy.deepcopy(self.store.rules)
        rules[0].update(dict(enabled=True)|kw)
        self.store.configure(rules)
        self.assertIsNone(self.store.jobs.get_nowait())
        self.ring = self.c.audio.recorder

    def tick(self,n,level=-10):
        for _ in range(n):
            seq = self.ring.advance()
            self.ring.accept(seq,seq)
            self.c.update(dict(rf=-15,audio=level,rds=-22,pilot=-10,clip=0))

    def test_merged_with_trigger_and_continuous_audio(self):
        self.enable()
        self.tick(80)
        self.tick(39,-52)
        self.assertFalse(self.received)
        self.tick(1,-52)
        self.assertEqual(len(self.received),1)
        self.tick(20,-52)
        self.tick(60)
        meta,pcm = self.store.jobs.get_nowait()
        self.assertEqual(pcm,list(range(21,201)))
        self.assertEqual((meta['phase'],meta['partial'],meta['seconds']),('both',False,45))
        self.assertEqual(len(self.received),2)
        self.assertTrue(self.store.jobs.empty())

    def test_long_trigger_and_return(self):
        self.rows[0]['delays']['audio']=300
        self.enable(before=2,after=3)
        self.tick(12)
        self.tick(1200,-53)
        a,pcm = self.store.jobs.get_nowait()
        self.assertEqual(pcm,list(range(5,25)))
        self.tick(12)
        b,pcm = self.store.jobs.get_nowait()
        self.assertEqual(pcm,list(range(1205,1225)))
        self.assertEqual((a['phase'],b['phase']),('start','end'))
        self.assertEqual(a['ident'],b['ident'])

    def test_sdr_gap(self):
        self.enable(types=['sdr'],before=2,after=2)
        self.tick(12)
        self.c.fault('USB')
        a,pcm = self.store.jobs.get_nowait()
        self.assertTrue(a['partial'])
        self.assertEqual(pcm,list(range(5,13)))
        self.c.fault('USB')
        self.tick(8)
        b,pcm = self.store.jobs.get_nowait()
        self.assertEqual(pcm,list(range(13,21)))
        self.assertTrue(b['partial'])
        self.assertEqual(a['ident'],b['ident'])

    def test_filters_and_station_change(self):
        self.enable(types=['rf'])
        self.tick(60,-53)
        self.tick(80)
        self.assertTrue(self.store.jobs.empty())
        other = monitor.Monitor(self.rows,print,True,self.dir/'local.json')
        self.assertIsNotNone(other.channels[0].audio.recorder)
        rows = [monitor.receiver(r) for r in self.rows]
        rows[0]['name']='Outra'
        self.app.receivers(rows)
        self.assertIsNone(self.c.audio.recorder)
        self.assertFalse(self.store.rules[0]['enabled'])
        for k,v in [('types',['bad']),('days',0),('after',61),('mb',31),('before',True)]:
            with self.assertRaises(ValueError):
                self.enable(**{k:v})

    def test_four_receivers_and_listening(self):
        feeds = [radio.AudioFeed() for _ in range(4)]
        raw = radio.synthetic()
        for feed in feeds:
            self.addCleanup(feed.stop)
            feed.record(radio.ClipRing(monitor.clip_rule(self.rows[0]),10,self.store.submit))
        q = feeds[0].subscribe()
        for f in feeds:
            radio.inspect(raw,f)
        limit = time.monotonic()+4
        while not all(f.recorder.blocks for f in feeds) and time.monotonic()<limit:
            time.sleep(.01)
        for f in feeds:
            self.assertEqual(len(f.recorder.blocks[0][1]),16000)
        self.assertEqual(q.get(timeout=1),feeds[0].recorder.blocks[0][1])
        feeds[0].unsubscribe(q)
        self.assertIsNotNone(feeds[0].source)

    def test_limits(self):
        for i in range(4):
            path=self.store.folder/f"{1 if i<3 else 2}-{i:032x}-start.mp3"
            with path.open('wb') as f:
                f.truncate(20_000_000)
            import os
            ts = time.time()-(90*86400 if i==2 else 10-i)
            os.utime(path,(ts,ts))
        self.store.scan()
        self.enable(mb=32)
        self.store.clean()
        self.assertEqual(len(self.store.index),2)
        self.assertEqual(len(list(self.store.folder.iterdir())),2)

    def test_codec(self):
        with patch.object(ctypes,'CDLL',side_effect=OSError):
            ext,data=radio.encode_clip([bytes(16000)])
        self.assertEqual(ext,'wav')
        with wave.open(io.BytesIO(data)) as f:
            self.assertEqual((f.getframerate(),f.getnchannels(),f.getnframes()),(32000,1,8000))
        ext,data=radio.encode_clip([bytes(16000)]*4)
        if ext=='mp3':
            self.assertTrue(11000<len(data)<15000)

    def test_telegram(self):
        bots = monitor.Bots(self.dir,'dummy','123')
        self.app.bot=bots
        self.app.emit=bots.emit
        self.enable(telegram=True,before=2,after=2)
        self.tick(12)
        self.tick(40,-53)
        name=self.store.write(self.store.jobs.get_nowait()[0],[bytes(16000)]*16)
        bot=bots.items[0]
        with patch('monitor.deliver') as send:
            bot.flush('private')
            send.assert_called_once()
        filename,meta=self.store.uploads.get_nowait()
        self.assertEqual(name,filename)
        with patch('monitor.telegram_photo') as media:
            self.store.upload(name,meta)
            media.assert_called_once()
            self.assertEqual(media.call_args.args[2]['chat_id'],123)
            bot.config['alert_types']={'1':['rf']}
            self.store.upload(name,meta)
            media.assert_called_once()

    def test_authenticated_logs(self):
        server=monitor.ThreadingHTTPServer(('127.0.0.1',0),monitor.handler(self.app,'test'))
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(server.shutdown)
        addr=server.server_address
        headers=login(addr,'test')|{'X-FM-Panel':'1'}
        rules=json.loads(call(addr,'/settings',headers)[2])['recordings']
        self.assertFalse(rules[0]['enabled'])
        rules[0].update(enabled=True,before=2,after=2)
        self.assertEqual(call(addr,'/settings/recordings',headers,rules)[0],200)
        self.store.jobs.get_nowait()
        self.ring=self.c.audio.recorder
        self.tick(20)
        self.tick(40,-54)
        meta,_=self.store.jobs.get_nowait()
        name=self.store.write(meta,[bytes(16000)]*16)
        while not self.h.queue.empty():
            self.h.collect(self.h.queue.get_nowait())
        self.h.flush(int(time.time()))
        self.assertEqual(json.loads(call(addr,'/api/logs',headers)[2])['recordings'],[[name]])
        path='/api/recording?file='+name
        self.assertEqual(call(addr,path)[0],401)
        self.assertEqual(call(addr,'/api/recording?file=../local.json',headers)[0],404)
        self.assertEqual(call(addr,path,headers)[2],self.store.read(name))
