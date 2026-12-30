"""Sinais FM sintetizados, limites isolados por emissora e acesso pelo painel."""
import base64
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

import numpy as np

import monitor
import radio
from test_sessions import call, login


def fm(tones, offset=0):
    t = np.arange(radio.BLOCK)/radio.FS
    deviation = sum(a*np.sin(2*np.pi*hz*t) for a,hz in tones)
    phase = 2*np.pi*((radio.RATE+offset)*t+np.cumsum(deviation)/radio.FS)
    iq = (.65*np.exp(1j*phase)).astype('complex64').view('f')
    return np.rint(127.5*(1+iq)).astype('u1').tobytes()


class Deviation(unittest.TestCase):
    def test_scale_and_sign(self):
        for hz in (37500,75000,82500):
            x = radio.inspect(fm([(hz,1000)],offset=1400))['mpx']
            for sign,k in [(1,'positive'),(-1,'negative')]:
                self.assertAlmostEqual(x[k],sign*hz/750,delta=1.2)

    def test_injections_and_deemphasis(self):
        raw = fm([(28000,8000),(6750,19000),(2250,57000),(1500,66500),
                  (1125,71250),(750,76000)])
        feed = radio.AudioFeed()
        a = radio.inspect(raw,feed)
        spec=a['mpx']['spectrum']
        self.assertEqual(len(spec),401)
        for hz,level in [(8000,-9),(19000,-21),(57000,-30),(66500,-34),(71250,-36),(76000,-40)]:
            self.assertAlmostEqual(max(spec[hz//200:hz//200+2]),level,delta=1)
        feed.us = 50
        b = radio.inspect(raw,feed)
        self.assertEqual(a['mpx'],b['mpx'])
        self.assertGreater(b['audio']-a['audio'],2.5)
        for v,expected in zip(a['mpx']['injection'],[9,3,2,1.5,1]):
            self.assertAlmostEqual(v,expected,delta=.18)
        self.assertEqual(radio.inspect(radio.synthetic())['mpx']['injection'][2:],[None]*3)

    def test_cascade_frequency_scale_and_window(self):
        raw=fm([(28000,8000),(6750,19000),(2250,57000),(1500,66500),
                (1125,71250),(750,76000)])
        path=radio.ModulationPath()
        meter=radio.ModulationMeter()
        meter.observe(radio.inspect(raw,path=path),1,False)
        m=radio.inspect(raw,path=path)
        for i in range(1,125):
            meter.observe(m,1+i/4,False)
        frame=meter.waterfall(0)
        self.assertEqual(len(frame['lines']),120)
        a,b=frame['lines'][-2:]
        self.assertEqual(meter.waterfall(a[0])['lines'],[b])
        self.assertEqual(meter.waterfall(b[0])['lines'],[])
        self.assertEqual(meter.waterfall(1)['base'],0)
        points=base64.b64decode(b[1])
        self.assertEqual(len(points),3201)
        for hz,level in [(8000,-8.56),(19000,-20.92),(57000,-30.46),(66500,-33.98),(71250,-36.48),(76000,-40)]:
            self.assertAlmostEqual(points[hz//25]/2-100,level,delta=.6)
        meter.observe(m,50,False)
        self.assertEqual(len(meter.cascade),1)
        meter.observe(m,50.25,True)
        self.assertFalse(meter.cascade)
        meter.observe(radio.inspect(raw,trim=8),50.5,False)
        self.assertFalse(meter.cascade)

    def test_hold_invalid_and_gaps(self):
        meter=radio.ModulationMeter(dict(radio.DEFAULT_MOD,hold=1,trim=2))
        m=radio.inspect(radio.synthetic())
        m['mpx'].update(positive=92,negative=-100)
        meter.observe(m,0,False)
        self.assertEqual(meter.current['negative'],-76.5)
        m['mpx'].update(negative=-91)
        meter.observe(m,.25,False)
        self.assertEqual(meter.current['peak'],102)
        meter.observe(m,1.5,False)
        self.assertEqual(meter.current['peak'],93.8)
        for i,bad in enumerate([dict(m,fading=.5),dict(m,mpx=None),dict(m,floor=-22),m]):
            meter.observe(bad,2+i,i==3)
            self.assertNotIn('total',meter.current)
        self.assertIsNone(meter.window(6)[-1][1])
        for i in range(300):
            meter.observe(m,6+i*.25,False)
        self.assertEqual(len(meter.window(80.8)),240)
        self.assertFalse(meter.window(141))

    def test_confidence_hysteresis(self):
        m=radio.inspect(radio.synthetic())
        good=dict(m,rf=-10,floor=-65,fading=.05,clip=0,mpx=dict(m['mpx'],transition=False))
        for override,reason in [(dict(floor=-54),'45 dB'),(dict(fading=.2),'amplitude'),
                                (dict(clip=.0002),'saturadas'),
                                (dict(mpx=dict(good['mpx'],transition=True)),'portadora')]:
            bad=dict(good,**override)
            meter=radio.ModulationMeter(dict(radio.DEFAULT_MOD,hold=1))
            def feed(blocks):
                for block in blocks:
                    meter.observe(block,len(meter.series)*.25,False)
                    self.assertIn('total',meter.current)
                return meter.current['quality']
            self.assertEqual(feed([good]*11),'Avaliando')
            self.assertEqual(feed([good]),'Alta')
            self.assertEqual(feed([bad]*7),'Alta')
            self.assertEqual(feed([bad]),'Moderada')
            self.assertIn(reason,meter.current['quality_detail'])
            self.assertEqual(feed([good]*7),'Moderada')
            self.assertEqual(feed([good]),'Alta')
            self.assertNotIn(reason,meter.current['quality_detail'])
            for _ in range(20):
                self.assertEqual(feed([bad]),'Alta')
                self.assertEqual(feed([good]),'Alta')
            meter.observe(good,30,False)
            self.assertEqual(meter.current['quality'],'Avaliando')
            meter.observe(bad,30.25,True)
            self.assertEqual(meter.current,dict(quality='RF baixa'))
            self.assertFalse(meter.quality_window)

    def test_validation(self):
        for key,bad in [('trim',11),('trim',-10.1),('trim',float('nan')),('hold',True),
                        ('us',60),('limit',111),('limit',89),('limit',100.2)]:
            with self.assertRaises(ValueError):
                radio.mod_settings(dict(radio.DEFAULT_MOD,**{key:bad}))


class Web(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=Path(tmp.name)/'local.json'
        self.rows=json.loads(Path('tests/dupla.json').read_text())
        self.app=monitor.Monitor(self.rows,lambda _:None,True,self.cfg)
        server=monitor.ThreadingHTTPServer(('127.0.0.1',0),monitor.handler(self.app,'admin'))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
        self.addr=server.server_address
        self.h={**login(self.addr,'admin'),'X-FM-Panel':'1'}
        self.data=json.loads(call(self.addr,'/api/modulation?slot=1',self.h)[2])
        self.edit=dict(slot=1,identity=self.data['identity'],before=self.data['settings'],
                       settings=dict(limit=110,us=50,trim=1.5,hold=5,power_limit=7.5))

    def test_page_and_scope(self):
        page=call(self.addr,'/modulacao',self.h)[2]
        self.assertIn(b'function toggleListening',page)
        self.assertNotIn(b'// SHARED LISTEN',page)
        self.assertEqual(call(self.addr,'/api/modulation')[0],401)
        self.assertEqual(call(self.addr,'/viewers',self.h,dict(action='create',name='plantao',
                         password='7',scope=monitor.station_keys(self.rows)[1:]))[0],200)
        h={**login(self.addr,'7','plantao'),'X-FM-Panel':'1'}
        data=json.loads(call(self.addr,'/api/modulation?slot=1',h)[2])
        self.assertEqual(data['slot'],2)
        self.assertNotIn('identity',data)
        self.assertTrue(data['read_only'])
        self.assertNotIn(self.rows[0]['name'],str(data))
        self.assertEqual(call(self.addr,'/settings/modulation',h,self.edit)[0],403)

        multi=json.loads(call(self.addr,'/api/modulation?slot=multi',h)[2])
        self.assertEqual([r['slot'] for r in multi['channels']],[2])
        self.assertNotIn(self.rows[0]['name'],str(multi))
        self.assertNotIn('port',multi['channels'][0])
        self.assertTrue(multi['read_only'])
        self.app.channels[0].mod.cascade.append((1,'privado'))
        grid=json.loads(call(self.addr,'/api/modulation?slot=1&after=0',h)[2])
        self.assertEqual(grid['slot'],2)
        self.assertNotIn('privado',str(grid))
        self.assertNotIn('identity',grid)
        stereo=json.loads(call(self.addr,'/api/modulation?slot=1&stereo=0',h)[2])
        self.assertEqual(stereo['slot'],2)
        self.assertNotIn('identity',stereo)
        self.assertNotIn(self.rows[0]['name'],str(stereo))
        self.assertIsNone(stereo['stereo'])

    def test_station_text_on_monitor(self):
        c=self.app.channels[0]
        text=dict(ps='CLASSICP',rt='Música <&> '.ljust(64,'X'))
        broadcast=dict(info=dict(text,pi=0xb8f3,artist='privado'),sync=True,
                       _images={'key':('image/png',b'privado')},history=['privado'])
        c.acquisition.received(os.getpid(),c.audio)
        c.update(dict(radio.inspect(radio.synthetic()),_broadcast=broadcast))
        def read(headers):
            return json.loads(call(self.addr,'/state',headers)[2])['channels']
        state=read(self.h)
        self.assertEqual(state[0]['rds_text'],text)
        self.assertNotIn('privado',str(state))
        self.assertNotIn('rds_text',state[1])
        self.assertNotIn('rds_text',self.app.state(display=True)['channels'][0])
        self.assertNotIn('rds_text',self.app.state()['channels'][0])
        refs=monitor.station_keys(self.rows)
        for i in (0,1):
            name='consulta'+str(i)
            self.assertEqual(call(self.addr,'/viewers',self.h,dict(action='create',name=name,
                             password='7',scope=[refs[i]]))[0],200)
            restricted=read({**login(self.addr,'7',name),'X-FM-Panel':'1'})
            self.assertEqual(len(restricted),1)
            self.assertEqual(restricted[0].get('rds_text'),None if i else text)
        c.broadcast=dict(broadcast,info={'ps':'PAN'})
        self.assertEqual(read(self.h)[0]['rds_text'],{'ps':'PAN'})
        c.broadcast=dict(broadcast,sync=False)
        self.assertNotIn('rds_text',read(self.h)[0])
        c.broadcast=broadcast
        c.acquisition.interrupted('USB')
        self.assertNotIn('rds_text',read(self.h)[0])
        c.fault('USB')
        self.assertNotIn('rds_text',read(self.h)[0])

    def test_rds_access_and_fault(self):
        url='/api/modulation?slot=1&rds=1'
        self.assertEqual(call(self.addr,url)[0],401)
        c=self.app.channels[0]
        c.acquisition.received(os.getpid(),c.audio)
        broadcast=dict(info=dict(ps='CLASSIC',rt='Texto'),sync=True,history=['privado'])
        c.update(dict(radio.inspect(radio.synthetic()),_broadcast=broadcast))
        self.assertNotIn('_broadcast',c.m)
        self.assertEqual(json.loads(call(self.addr,url,self.h)[2])['broadcast'],broadcast)
        c.broadcast=dict(broadcast,_images={'key':('image/png',b'picture')})
        image='/api/rds2?slot=1&id=key'
        self.assertEqual(call(self.addr,image)[0],401)
        self.assertEqual(call(self.addr,image,self.h)[2],b'picture')
        self.assertNotIn(b'_images',call(self.addr,url,self.h)[2])
        self.assertEqual(self.app.multichannel_view()['channels'][0]['service'],broadcast['info'])
        self.assertNotIn('privado',str(self.app.modulation_view(1)))
        self.assertEqual(call(self.addr,'/viewers',self.h,dict(action='create',name='restrito',
                         password='7',scope=monitor.station_keys(self.rows)[1:]))[0],200)
        h={**login(self.addr,'7','restrito'),'X-FM-Panel':'1'}
        self.assertEqual(call(self.addr,image,h)[0],404)
        data=json.loads(call(self.addr,url,h)[2])
        self.assertEqual(data['slot'],2)
        self.assertNotIn('privado',str(data))
        self.assertEqual(data['service'],{})
        for suffix in ['','&after=0','&stereo=0']:
            data=json.loads(call(self.addr,url.split('&')[0]+suffix,self.h)[2])
            self.assertEqual(data['service'],broadcast['info'])
            self.assertNotIn('history',data['service'])
        c.fault('USB')
        self.assertEqual(call(self.addr,image,self.h)[0],404)
        self.assertIsNone(json.loads(call(self.addr,url,self.h)[2])['broadcast'])
        self.assertFalse(self.app.multichannel_view()['channels'][0]['service'])

    def test_gallery(self):
        from test_rds2 import png, sample_jpeg, transfer
        from unittest.mock import patch
        url='/api/modulation?slot=1&rds=1'
        def data():
            return json.loads(call(self.addr,url,self.h)[2])
        def wait(app):
            worker=app.gallery.thread
            if worker:
                worker.join(4)
                self.assertFalse(worker.is_alive())
        c=self.app.channels[0]
        c.acquisition.received(os.getpid(),c.audio)
        def save(blob,stamp,logo=False):
            d=radio.BroadcastDecoder(radio.RDSDecoder)
            d.pi=0xb8f3
            for i,row in enumerate(transfer(blob,aid=0xff7f if logo else 0xff80,crc=not logo)):
                d.receive(*row,10+i*.1)
            self.assertEqual(len(d.completed),1)
            d.completed[0][0]['at']=stamp
            c.update(dict(radio.inspect(radio.synthetic()),_broadcast=dict(info={},_completed=d.completed)))
            wait(self.app)
            return '/api/rds2?slot=1&id='+d.completed[0][0]['id']
        self.assertEqual(data()['gallery'],[])
        self.assertNotIn('gallery',self.data)
        first=save(png(),1)
        logo=save(sample_jpeg(),2,True)
        original=data()['gallery'][0]
        self.assertEqual((original['pi'],original['kind'],original['crc']),(0xb8f3,'logo','Não anunciado'))
        self.assertNotIn('_completed',str(data()))
        save(png(3),3)
        save(png(4),4)
        save(sample_jpeg(),5,True)
        self.assertEqual([r['at'] for r in data()['gallery']],[4,3,2,1])
        self.assertEqual(call(self.addr,first,self.h)[2],png())
        with patch.object(self.app.gallery,'_store',side_effect=OSError('sem espaço')):
            save(png(5),6)
        self.assertTrue(data()['galleryError'])
        self.assertEqual([r['at'] for r in data()['gallery']],[4,3,2,1])
        save(png(5),7)
        self.assertFalse(data()['galleryError'])
        c.fault('USB')
        self.assertIsNone(data()['broadcast'])
        history=data()['gallery']
        self.assertEqual([r['at'] for r in history],[7,4,3,2])
        self.assertEqual(history[-1],original)
        self.assertEqual(call(self.addr,first,self.h)[0],404)
        self.assertEqual(call(self.addr,logo,self.h)[2],sample_jpeg())
        self.assertEqual(call(self.addr,logo)[0],401)
        self.assertEqual(call(self.addr,logo.replace('slot=1','slot=2'),self.h)[0],404)
        self.assertEqual(call(self.addr,'/viewers',self.h,dict(action='create',name='restrito',
                        password='7',scope=monitor.station_keys(self.rows)[1:]))[0],200)
        h={**login(self.addr,'7','restrito'),'X-FM-Panel':'1'}
        self.assertEqual(call(self.addr,logo,h)[0],404)
        self.assertEqual(json.loads(call(self.addr,url,h)[2])['gallery'],[])
        app=monitor.Monitor(self.rows,lambda _:None,True,self.cfg)
        wait(app)
        self.assertEqual(app.modulation_view(1,rds=True)['gallery'],history)
        self.assertEqual(app.rds_image(1,original['id'],None)[1],sample_jpeg())
        changes=[monitor.receiver(p) for p in self.rows]
        name=changes[0]['name']
        changes[0]['name']='Outra FM'
        app.receivers(changes)
        wait(app)
        self.assertFalse(app.modulation_view(1,rds=True)['gallery'])
        self.assertIsNone(app.rds_image(1,original['id'],None))
        changes[0]['name']=name
        app.receivers(changes)
        wait(app)
        self.assertEqual(app.modulation_view(1,rds=True)['gallery'],history)

    def test_stereo_access_and_fault(self):
        url='/api/modulation?slot=1&stereo='
        self.assertEqual(call(self.addr,url+'0')[0],401)
        self.assertEqual(call(self.addr,url+'bad',self.h)[0],400)
        c=self.app.channels[0]
        self.addCleanup(c.audio.stop)
        c.acquisition.received(os.getpid(),c.audio)
        c.update(radio.inspect(radio.synthetic()))
        def fetch():
            return json.loads(call(self.addr,url+'0',self.h)[2])
        self.assertIsNone(fetch()['stereo'])
        q=c.audio.subscribe(sync=True)
        c.update(radio.inspect(radio.synthetic(),c.audio))
        q.get(timeout=2)
        data=fetch()
        self.assertTrue(data['stereo']['rows'][0]['locked'])
        self.assertEqual(len(data['spectrum']),401)
        self.assertNotIn('cascade',data)
        self.assertNotIn('stereo',self.data)
        c.fault('USB')
        self.assertIsNone(fetch()['stereo'])
        self.assertIsNone(fetch()['spectrum'])

    def test_cascade_lifecycle(self):
        def query(after):
            return json.loads(call(self.addr,'/api/modulation?slot=1&after='+str(after),self.h)[2])
        self.assertEqual(call(self.addr,'/api/modulation?slot=1&after=xyz',self.h)[0],400)
        self.assertEqual(call(self.addr,'/api/modulation?slot=1&after=0')[0],401)
        self.assertNotIn('cascade',self.data)
        c=self.app.channels[0]
        c.acquisition.received(os.getpid(),c.audio)
        c.update(radio.inspect(radio.synthetic()))
        self.assertNotIn('line',c.m)
        self.assertNotIn('line',c.mod.current)
        data=query(0)
        self.assertNotIn('series',data)
        self.assertIsNone(data['power'])
        stamp,line=data['cascade']['lines'][0]
        self.assertEqual(len(base64.b64decode(line)),3201)
        self.assertEqual(query(stamp)['cascade'],dict(base=stamp,lines=[]))
        c.acquisition.snapshot=lambda:dict(receiving=False)
        self.assertEqual(query(stamp)['cascade'],dict(base=0,lines=[]))
        self.assertIsNone(query(0)['lr'])

    def test_multichannel(self):
        def view():
            return json.loads(call(self.addr,'/api/modulation?slot=multi',self.h)[2])['channels']
        self.assertEqual(call(self.addr,'/api/modulation?slot=multi')[0],401)
        ch=self.app.channels[0]
        ch.acquisition.received(os.getpid(),ch.audio)
        ch.update(radio.inspect(radio.synthetic()))
        a,b=view()
        self.assertEqual(a['status'],'Normal')
        self.assertEqual(a['current'],ch.mod.current)
        self.assertEqual(len(a['spectrum']),401)
        self.assertNotIn('spectrum',ch.m)
        self.assertNotIn('spectrum',ch.mod.current)
        self.assertGreater(a['seconds'],0)
        self.assertIsNone(a['power'])
        self.assertIsNone(b['signal'])
        ch.below['audio']=.25
        self.assertEqual(view()[0]['status'],'Contagem')
        ch.active['audio']='Teste'
        self.assertEqual(view()[0]['status'],'Em alerta')
        ch.mod.power=7.3
        self.assertEqual(view()[0]['power'],7.3)
        ch.acquisition.snapshot=lambda:dict(receiving=False)
        stale=view()[0]
        for key in ('power','spectrum','signal','ppm'):
            self.assertIsNone(stale[key])
        self.assertNotIn('total',stale['current'])
        ch.fault('Sem USB')
        self.assertEqual(view()[0]['status'],'Falha')
        ch.p['enabled']=False
        self.assertEqual([r['slot'] for r in view()],[2])

    def test_upgrade_legacy_file(self):
        old=dict(limit=103,us=50,trim=-.5,hold=1)
        path=self.cfg.with_suffix('.modulation.json')
        path.write_text(json.dumps({self.data['identity']:old}))
        app=monitor.Monitor(self.rows,lambda _:None,True,self.cfg)
        before=app.modulation_view(1)['settings']
        self.assertEqual(before,dict(old,power_limit=8))
        self.assertEqual(json.loads(path.read_text())[self.data['identity']],old)
        app.set_mod(dict(self.edit,before=before,settings=dict(before,power_limit=-1.5)))
        self.assertEqual(json.loads(path.read_text())[self.data['identity']],old)
        self.assertEqual(app.channels[0].audio.trim,-.5)
        self.assertIn('analysis',app.modulation_view(1))

    def test_change_and_reload(self):
        def save(edit):
            return call(self.addr,'/settings/modulation',self.h,edit)[0]
        self.assertEqual(save(self.edit),200)
        self.assertEqual(save(self.edit),400)
        other=monitor.Monitor(self.rows,lambda _:None,True,self.cfg)
        self.assertEqual(other.channels[0].audio.us,50)
        self.assertEqual(other.modulation_view(1)['settings'],self.edit['settings'])
        self.assertEqual(other.modulation_view(2)['settings'],radio.DEFAULT_MOD)
        channel=other.channels[0]
        channel.update(radio.inspect(radio.synthetic()))
        self.assertIn('total',channel.state()['modulation'])
        self.assertNotIn('mpx',channel.m)
        self.assertNotIn('total',other.modulation_view(1)['current'])
        channel.fault('USB desconectada')
        self.assertNotIn('total',channel.state()['modulation'])
        rows=[monitor.receiver(r) for r in other.rows]
        rows[0]['name']='Outra FM'
        other.receivers(rows)
        self.assertEqual(other.modulation_view(1)['settings'],radio.DEFAULT_MOD)
        self.assertFalse(other.modulation_view(1)['series'])
        with self.assertRaises(ValueError):
            other.set_mod(self.edit)
