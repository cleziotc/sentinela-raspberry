"""Auditoria pelo servidor HTTP e pelo diário persistente, sem credenciais reais."""
import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import appliance
import monitor
from test_sessions import call, login


class AuditPanel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.app = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()),
                                   lambda _: None, True, path/'local.json')
        self.app.bot = monitor.Bots(path)
        self.box = Mock()
        self.box.info.return_value = dict(ip='127.0.0.1', ready=True)
        self.web = monitor.handler(self.app, 'adm-segredo', self.box)
        self.addr = self.serve(self.web)
        self.admin = self.signed()

    def serve(self, panel):
        s = monitor.ThreadingHTTPServer(('127.0.0.1',0), panel)
        threading.Thread(target=s.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return s.server_address

    def signed(self, user='fm', secret='adm-segredo'):
        return dict(login(self.addr, secret, user), **{'X-FM-Panel':'1'})

    def rows(self, query=''):
        status, _, body = call(self.addr, '/api/audit?'+query, self.admin)
        self.assertEqual(status, 200)
        return json.loads(body)['rows']

    def post(self, path, body, expected=200):
        self.assertEqual(call(self.addr,path,self.admin,body)[0],expected)

    def viewer(self):
        self.post('/viewers',dict(action='create',name='plantao',password='x-segredo'))
        return self.signed('plantao','x-segredo')

    def test_auth_and_privacy(self):
        h = self.viewer()
        self.assertEqual(call(self.addr,'/api/audit')[0],401)
        self.assertEqual(self.rows()[0]['actor'],'(sem sessão)')
        self.assertEqual(call(self.addr,'/api/audit',h)[0],403)
        self.assertEqual(call(self.addr,'/limits',h,[])[0],403)
        hdmi = self.serve(monitor.handler(self.app,'',display=True))
        self.assertEqual(call(hdmi,'/api/audit')[0],404)
        self.assertNotIn(b'plantao',call(hdmi,'/state')[2])
        self.assertEqual(call(self.addr,'/logout',h,{})[0],200)
        login(self.addr,'senha-falsa','plantao',401)
        events = self.rows('actor=plantao&order=asc')
        self.assertEqual([e['action'] for e in events],['Login','Monitor','Acesso','Acesso','Logout','Login'])
        self.assertEqual([e['result'] for e in events],['Sucesso','Sucesso','Negado','Negado','Sucesso','Falha'])
        self.assertEqual(events[0]['ref'],events[4]['ref'])
        self.assertEqual(events[0]['ip'],'127.0.0.1')
        self.assertIn('Duração',events[4]['detail'])
        self.assertEqual(self.rows('result=Falha&action=Login'),events[-1:])
        contents = self.app.audit.path.read_bytes()
        for secret in ('segredo','senha-falsa',h['Cookie'].split('=')[1],h['X-FM-Session'],
                       self.admin['X-FM-Session'],self.app.viewers.users['plantao']['hash']):
            self.assertNotIn(secret.encode(),contents)

    def test_closed_browser_expires_once(self):
        store = self.web.session_store
        with patch('monitor.time.monotonic',return_value=100) as clock, patch(
                'monitor.time.time', return_value=1800000000) as wall:
            h = self.viewer()
            clock.return_value += 901
            wall.return_value += 901
            store.sweep()
            store.sweep()
            # O administrador também pode ter expirado. A consulta usa uma nova sessão.
            self.admin = self.signed()
            events = self.rows('actor=plantao')
            self.assertEqual([e['action'] for e in events],['Expiração','Monitor','Login'])
            self.assertEqual(events[0]['ts'],1800000900)
            self.assertIn('00:15:00',events[0]['detail'])
            self.assertEqual(call(self.addr,'/state',h)[0],401)
            self.assertEqual(len(self.rows('actor=plantao')),3)

    def test_revocation_and_restart(self):
        h = self.viewer()
        self.post('/viewers',dict(action='reset',name='plantao',password='outra'))
        self.assertEqual(self.rows('actor=plantao')[0]['action'],'Encerramento')
        self.assertEqual(call(self.addr,'/state',h)[0],401)
        self.post('/viewers',dict(action='remove',name='plantao'))
        self.assertEqual(len(self.rows(urlencode(dict(action='Usuários')))),3)
        disk = appliance.Audit(self.app.audit.path)
        disk.maintain(startup=True)
        disk.maintain(startup=True)
        ends = self.rows('actor=fm&action=Encerramento')
        self.assertEqual(len(ends),1)
        self.assertIn('reinício',ends[0]['detail'])

    def test_real_settings_diffs_and_requests(self):
        rows = copy.deepcopy(self.app.rows)
        rows[1]['limits']['audio'] = -38
        rows[0]['delays']['rf'] = 7
        self.post('/limits',[dict(limits=r['limits'],delays=r['delays']) for r in rows])
        detail = self.rows()[0]['detail']
        for text in ('Canal 01','Canal 02','RF · tempo 3 → 7 s','Áudio · limite -35 → -38 dBr'):
            self.assertIn(text,detail)
        self.post('/limits',[],400)
        self.assertEqual(self.rows()[0]['result'],'Falha')
        rows[0].update(mhz=90.1,agc=True,ppm=12,window=2)
        settings = [monitor.receiver(r) for r in rows]
        self.post('/receivers',settings,400)
        self.post('/receivers',dict(rows=settings,choices={'1':dict(
            before=['Classic Pan',88.3],linked=[],remove=[],reset=False)}))
        detail = self.rows()[0]['detail']
        for text in ('88,3 → 90,1 MHz','AGC · inativo → ativo','0 → 12 ppm','1 → 2 s'):
            self.assertIn(text,detail)
        self.post('/update/install',{},202)
        self.assertEqual(self.rows()[0]['result'],'Solicitado')
        self.box.request.side_effect = FileExistsError()
        self.post('/update/check',{},409)
        self.assertEqual(self.rows()[0]['result'],'Falha')

    def test_telegram_redaction(self):
        token = '12345678:'+'X'*30
        self.post('/telegram',dict(enabled=False,owner='987654',chat='-876543',
                                   token=token,daily_enabled=False,daily_time='20:45'))
        detail = self.rows()[0]['detail']
        self.assertIn('20:45',detail)
        self.assertIn('Token alterado',detail)
        for text in (token,'987654','-876543'):
            self.assertNotIn(text.encode(),self.app.audit.path.read_bytes())

    def test_filters_paging_retention(self):
        disk = self.app.audit
        now = 1800000000
        disk.record('antigo','','Login','Falha','',ts=now-90*86400)
        for i in range(52):
            disk.record('operador','','Login','Falha',str(i),ts=now-3601)
        self.assertFalse(disk.read({'hours':1,'actor':'operador'},now)['rows'])
        data = disk.read(dict(hours=2160,actor='operador',page=1),now)
        self.assertEqual(data['count'],52)
        self.assertEqual([e['detail'] for e in data['rows']],['1','0'])
        with patch('appliance.time.time',return_value=now):
            disk.maintain()
        with sqlite3.connect(disk.path) as db:
            self.assertFalse(db.execute("SELECT 1 FROM audit WHERE actor='antigo'").fetchall())
        self.assertEqual(call(self.addr,'/api/audit?order=xx',self.admin)[0],400)

    def test_rate_limit(self):
        for _ in range(6):
            login(self.addr,'incorreta','fm',401)
        for _ in range(2):
            login(self.addr,'incorreta','fm',429)
        self.assertEqual(len(self.rows('action=Login&result=Negado')),1)
