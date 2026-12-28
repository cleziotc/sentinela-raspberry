"""Painéis, contas por emissora e alertas, sem rede externa nem SDR."""
import json
import shutil
import sqlite3
import subprocess
import time
import unittest
from unittest.mock import patch

import appliance
import monitor
import test_viewers
from test_sessions import call


class Panels(unittest.TestCase):
    request = test_viewers.Access.request
    server = test_viewers.Access.server

    def setUp(self):
        test_viewers.Access.setUp(self)
        self.refs = monitor.station_keys(self.app.rows)
        self.panels = self.app.panels
        self.secret = 'a'*64

    def poll(self,body=None,secret=None,status=200):
        headers = {'Content-Type':'application/json','Authorization':'Bearer '+(secret or self.secret)}
        code,meta,raw = call(self.web,'/api/panel/v1',headers,body or {})
        self.assertEqual(code,status)
        self.assertEqual(meta.get('Cache-Control'),'no-store')
        self.assertNotIn(self.secret,raw.decode())
        return json.loads(raw)

    def pair(self):
        first = self.poll()
        self.assertEqual(first['status'],'pending')
        self.assertNotIn('stations',first)
        self.assertEqual(first['code'],self.poll()['code'])
        self.assertNotIn(first['code'],self.request('/settings/panels').decode())
        result = json.loads(self.request('/settings/panels',body=dict(action='pair',name='Opec',
                            scope=self.refs[1:],alerts={'2':[1]},code=first['code'])))
        self.assertNotIn('digest',str(result))
        self.assertEqual(result['pending'],0)
        self.assertEqual(result['devices'][0]['status'],'waiting')
        return result['devices'][0]['id']

    def test_pair_edit_status_revoke(self):
        self.poll(secret='x',status=401)
        self.poll(dict(cpu=101),status=400)
        ident = self.pair()
        c = self.app.channels[1]
        c.m = dict(rf=-31)
        c.below['rds'] = 3
        c.active['audio'] = True
        c.incidents.begin('audio',monitor.SILENCE)
        info = self.poll(dict(ip='192.168.1.30',version='0.1',cpu=7,temp=50))
        self.assertEqual(info['layout'],'columns')
        station, = info['stations']
        self.assertEqual(station['slot'],2)
        self.assertNotIn('Classic Pan',str(info))
        self.assertNotIn('limits',station)
        self.assertNotIn('port',station)
        self.assertEqual(station['signals']['audio']['state'],'fault')
        self.assertEqual(station['signals']['rds']['state'],'countdown')
        self.assertEqual(station['incidents'][0]['label'],monitor.SILENCE)
        c.active['rf'] = True
        self.assertEqual(self.poll()['stations'][0]['signals']['audio']['state'],'suspended')
        public = json.loads(self.request('/settings'))['panels']
        self.assertEqual(public['devices'][0]['status'],'online')
        edit = dict(action='edit',name='Diretoria',id=ident,scope=self.refs[:1],alerts={'2':[1]})
        self.request('/settings/panels',body=edit,status=400)
        self.request('/settings/panels',body=dict(edit,alerts={}))
        self.assertEqual(self.poll()['stations'][0]['slot'],1)
        self.assertEqual(self.poll()['name'],'Diretoria')
        self.app.rows[0]['name']='Outra rádio'
        self.assertEqual(self.poll()['stations'],[])
        self.request('/settings/panels',body=dict(action='revoke',id=ident))
        self.assertEqual(self.poll()['status'],'pending')
        self.assertNotIn(self.secret,self.panels.path.read_text())

    def test_invalid_and_expired(self):
        code = self.poll()['code']
        with patch('monitor.time.monotonic',return_value=time.monotonic()+601):
            with self.assertRaises(ValueError):
                self.panels.change(dict(action='pair',code=code,name='Opec',scope=self.refs,alerts={}))
        self.assertFalse(self.panels.public()['devices'])

    def bots(self):
        group = monitor.Bots(self.config.parent,'teste','111')
        group.items[1] = monitor.Bot(self.config.parent,'teste2','222',2)
        for bot in group.items:
            bot.monitor = self.app
        self.app.bot = group
        self.app.emit = group.emit
        return group.items[:2]

    def test_alert_and_return_once_even_after_restart(self):
        first,second = self.bots()
        self.pair()
        with patch('monitor.time.monotonic') as clock, patch('monitor.tg_api') as tg:
            clock.return_value = 1000
            self.poll()
            clock.return_value = 1059
            self.panels.tick()
            first.flush('private')
            tg.assert_not_called()
            clock.return_value = 1060
            self.panels.tick()
            self.panels.tick()
            self.assertEqual(self.panels.public()['devices'][0]['status'],'offline')
            first.flush('private')
            second.flush('private')
            tg.assert_called_once()
            self.assertIn('Jovem Pan',tg.call_args.kwargs['text'])
            self.assertIn('Opec',tg.call_args.kwargs['text'])
            self.assertEqual(tg.call_args.kwargs['chat_id'],111)
            self.app.panels = restored = monitor.RemotePanels(self.app,self.panels.path)
            clock.return_value = 1150
            restored.tick()
            self.assertEqual(self.poll()['status'],'ok')
            restored.tick()
            restored.tick()
            first.flush('private')
            second.flush('private')
            self.assertEqual(tg.call_count,2)
            self.assertIn('reconectado',tg.call_args.kwargs['text'])
            self.assertEqual(restored.public()['devices'][0]['status'],'online')

    def test_revoked_panel_cancels_queued_message(self):
        first,_ = self.bots()
        ident = self.pair()
        self.poll()
        with patch('monitor.time.monotonic',return_value=time.monotonic()+65):
            self.panels.tick()
        self.panels.change(dict(action='revoke',id=ident))
        with patch('monitor.deliver') as send:
            first.flush('private')
            send.assert_not_called()

    def restricted(self):
        self.request('/viewers',body=dict(action='create',name='plantao',password='7',scope=self.refs[1:]))
        self.assertEqual(json.loads(self.request('/settings'))['viewer_scopes']['plantao'],self.refs[1:])

    def test_station_permission_and_session(self):
        self.restricted()
        data=json.loads(self.request('/state',self.viewer))
        self.assertEqual([r['slot'] for r in data['rows']],[2])
        self.assertEqual(len(data['channels']),1)
        self.request('/api/audio/1',self.viewer,status=403)
        self.request('/settings/panels',self.viewer,status=403)
        self.request('/settings/panels',self.viewer,body={},status=403)
        self.request('/api/audit',self.viewer,status=403)
        self.request('/viewers',body=dict(action='access',name='plantao',scope=self.refs[:1]))
        self.request('/state',self.viewer,status=401)
        self.tokens.clear()
        self.assertEqual(json.loads(self.request('/state',self.viewer))['rows'][0]['slot'],1)
        self.app.rows[0]['mhz']=89.1
        self.assertEqual(json.loads(self.request('/state',self.viewer))['rows'],[])

    def test_history_analytics_pdf_and_old_recordings(self):
        self.restricted()
        h=self.app.history=appliance.History(self.config.with_suffix('.sqlite'))
        now=int(time.time())
        ids=[]
        for i,(n,name,mhz) in enumerate(self.refs+[[2,'Outra FM',95.1]],1):
            ident=str(n)+'-'+str(i)*32
            ids.append(ident)
            h.append(n,dict(name=name,mhz=mhz),event=('rf','alert','RF baixa',None,dict(clip_id=ident)),timestamp=now-60)
            h.collect(h.queue.get_nowait())
        h.flush(now)
        with sqlite3.connect(h.path) as db:
            db.execute('DROP INDEX event_clip')
            db.execute('ALTER TABLE events DROP COLUMN clip_ref')
        h.initialized=False
        h.flush(now)
        for route in ['/api/logs','/api/series','/api/logs.pdf']:
            self.request(route+'?station=1',self.viewer,status=403)
        for route in ['/api/logs','/api/series']:
            data=json.loads(self.request(route,self.viewer))
            self.assertEqual([r[2] for r in data['stations']],['Jovem Pan'])
            if route=='/api/logs':
                self.assertEqual(len(data['rows']),1)
        with patch.object(self.app.clips,'read',return_value=b'clip') as read:
            for key in ids:
                self.request('/api/recording?file='+key+'-start.wav',self.viewer,status=200 if key==ids[1] else 404)
            read.assert_called_once()
        if shutil.which('pdftotext'):
            doc=self.request('/api/logs.pdf',self.viewer)
            content=subprocess.check_output(['pdftotext','-','-'],input=doc).decode()
            self.assertIn('Jovem Pan',content)
            self.assertNotIn('Classic Pan',content)
            self.assertNotIn('Outra FM',content)
