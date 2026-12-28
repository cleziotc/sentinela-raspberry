"""Exportação de eventos e auditoria pelo painel autenticado."""
import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import appliance
import monitor
from test_sessions import call, login


class LogPDFTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.history = appliance.History(self.base/'rf.db')
        self.now = int(time.time())
        self.history.flush(self.now)
        self.app = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()),lambda _:None,True,
                                   self.base/'local.json',self.history)
        self.addr = self.serve(monitor.handler(self.app,'adm-password'))
        self.admin = login(self.addr,'adm-password')
        self.headers = dict(self.admin,**{'X-FM-Panel':'1'})

    def serve(self,handler):
        server = monitor.ThreadingHTTPServer(('127.0.0.1',0),handler)
        threading.Thread(target=server.serve_forever,args=(.01,),daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address

    def download(self,query='',headers=None,route='logs'):
        status,fields,pdf = call(self.addr,'/api/'+route+'.pdf?'+query,headers or self.admin)
        self.assertEqual(status,200)
        self.assertEqual(fields['Content-Type'],'application/pdf')
        self.assertIn('attachment',fields['Content-Disposition'])
        self.assertIn('no-store',fields['Cache-Control'])
        self.assertEqual(int(fields['Content-Length']),len(pdf))
        self.assertTrue(pdf.startswith(b'%PDF-') and pdf.rstrip().endswith(b'%%EOF'))
        return pdf

    def extract(self,pdf):
        if not shutil.which('pdftotext'):
            self.skipTest('Poppler opcional na bancada')
        return subprocess.check_output(['pdftotext','-layout','-','-'],input=pdf).decode()

    def test_diagnostic_at_trigger(self):
        c=self.app.channels[0]
        reading=dict(rf=-24,clip=0,offset_hz=88.3,audio=-12,pilot=-24,rds=-39,floor=-70,fading=.05)
        for _ in range(124):
            c.update(reading.copy())
        for _ in range(12):
            c.update(dict(reading,rf=-47))
        while not self.history.queue.empty():
            self.history.collect(self.history.queue.get_nowait())
        self.history.flush(self.now)
        text=self.extract(self.download())
        self.assertIn('Último desvio válido +1,00 ppm',text)
        self.assertIn('Piso -70,0',text)
        self.assertIn('Disparo',text)

    def test_session_viewer_and_local_output(self):
        self.assertEqual(call(self.addr,'/api/logs.pdf')[0],401)
        self.assertEqual(call(self.addr,'/viewers',self.headers,
                         dict(action='create',name='plantao',password='password-x'))[0],200)
        user = login(self.addr,'password-x','plantao')
        self.assertEqual(call(self.addr,'/api/audit.pdf',user)[0],403)
        self.download(headers=user)
        hdmi = self.serve(monitor.handler(self.app,'',display=True))
        self.assertEqual(call(hdmi,'/api/logs.pdf')[0],404)
        self.assertEqual(call(hdmi,'/api/audit.pdf')[0],404)
        for query in ('page=1','hours=3','station=-2','metric=x','kind=x','order=abc','station=100','actor=fm'):
            self.assertEqual(call(self.addr,'/api/logs.pdf?'+query,self.admin)[0],400)

    def test_every_page_exact_selection_and_order(self):
        def add(offset,label,key='rf',kind='alert',name='Rádio Sul'):
            self.history.collect((self.now-offset,2,name,91.1,None,(key,kind,label,None)))
        for i in range(57):
            add(1000-i,f'card{i:03}')
        add(2,'EXCLUIR0',name='Sintonia anterior')
        add(20,'EXCLUIR1',key='audio')
        add(30,'EXCLUIR2',kind='recovery')
        add(90000,'EXCLUIR3')
        self.history.flush(self.now)
        q = 'hours=24&station=1&order=asc&kind=alert&metric=rf'
        page = json.loads(call(self.addr,'/api/logs?'+q,self.admin)[2])
        self.assertEqual(len(page['rows']),50)
        self.assertEqual(page['count'],57)
        report = self.download(q)
        text = self.extract(report)
        self.assertEqual(text.count('\f'),20)
        self.assertEqual(re.findall(r'card\d+',text),[f'card{i:03}' for i in range(57)])
        self.assertNotIn('EXCLUIR',text)
        self.assertIn('Sem curva disponível',text)
        self.assertIn('Tempo em falha',text)
        full = self.extract(self.download('hours=2160'))
        self.assertEqual(full.count('EXCLUIR'),4)
        self.assertLess(full.index('card056'),full.index('card000'))
        self.assertNotIn('Tempo em falha',full)

    def test_history_migration_and_minute_context(self):
        path = self.base/'old.db'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE events(id INTEGER PRIMARY KEY,ts INTEGER,station INTEGER,metric TEXT,kind TEXT,detail TEXT,duration INTEGER)')
            db.execute("INSERT INTO events VALUES(1,?,1,'audio','alert','limite -35 dBr',NULL)",(self.now-45,))
        h = self.app.history = appliance.History(path)
        for v in [-55,-11]:
            h.collect((self.now-45,2,'Rádio Sul',91.1,[-25,v,-30,-36],None))
        h.flush(self.now)
        with sqlite3.connect(path) as db:
            series = monitor.pdf_series(db,1,'audio',self.now-45,'limite -35 dBr',None,self.now)
            self.assertEqual(series['points'],[(5,-55,-33,-11)])
            self.assertEqual(series['limit'],-35)
            self.assertIsNone(monitor.pdf_series(db,1,'sdr',self.now,'',None,self.now))
            self.assertIsNone(monitor.pdf_series(db,2,'audio',self.now,'',None,self.now))
        self.assertIn('Histórico por minuto',self.extract(self.download()))

    def test_trace_trigger_recovery_and_retention(self):
        c = self.app.channels[0]
        t = self.now-100
        with patch('time.time',side_effect=lambda:t),patch('time.monotonic',side_effect=lambda:t):
            for n in range(360):
                t += .25
                c.update(dict(audio=-55 if 280<=n<340 else -10,rf=-10,rds=-32,pilot=-22,clip=0))
        h = self.history
        while not h.queue.empty():
            h.collect(h.queue.get_nowait())
        h.flush(self.now)
        with sqlite3.connect(h.path) as db:
            rows = list(db.execute('SELECT ts,station,metric,detail,evidence FROM events ORDER BY id'))
            self.assertEqual(len(rows),2)
            series = [monitor.pdf_series(db,sid,k,ts,d,blob,self.now) for ts,sid,k,d,blob in rows]
            self.assertTrue(all(s['fine'] and s['limit']==-35 and len(s['points'])==240 for s in series))
            self.assertEqual(series[0]['incident'],series[1]['incident'])
            self.assertEqual(series[0]['mark'],50)
            self.assertEqual(series[1]['mark'],58)
        report = self.download('station=1&metric=audio&kind=recovery')
        h.flush(self.now+91*86400)
        with sqlite3.connect(h.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0],0)
        text = self.extract(report)
        self.assertIn('00:00:15',text)
        self.assertEqual(text.count('Captura de 60 s'),1)
        self.assertIn('Disparo',text)

    def test_audit_filter_and_long_details(self):
        self.app.audit.record('operador','192.0.2.7','Telegram','Sucesso','ação\n'*150+'fim-do-registro','ABC123')
        self.app.audit.record('operador','192.0.2.7','Login','Falha','EXCLUIR')
        doc = self.download('actor=operador&action=Telegram&result=Sucesso',route='audit')
        data = self.app.audit.read(dict(action='Exportação PDF'),int(time.time()))
        self.assertEqual(data['count'],1)
        text = self.extract(doc)
        self.assertGreater(text.count('\f'),2)
        self.assertIn('fim-do-registro',text)
        self.assertNotIn('EXCLUIR',text)
        self.assertNotIn(self.admin['X-FM-Session'],text)
        self.assertIn('192.0.2.7',text)
