"""Regressão do seletor local, com serviço, sessões e SQLite de teste."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import appliance
import monitor
import restore
from test_sessions import call, login


class LocalVersions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.host = self.data/'releases/v0.3.3'
        self.host.mkdir(parents=True)
        (self.host/'VERSION').write_text('0.3.3')
        shutil.copy('admin.html', self.host)
        self.source = self.host.parent/'v0.3.1-1234567890abcdef'
        self.source.mkdir()
        for name in restore.FILES:
            (self.source/name).write_text('0.3.1' if name=='VERSION' else name)
        pins = patch.object(restore,'COMPATIBLE',{'0.3.1':restore.fingerprint(self.source)})
        pins.start()
        self.addCleanup(pins.stop)
        self.manager = self.new()
        self.box = Mock()
        self.box.update_info.return_value = dict(busy=False,available=True)
        self.baseline = dict(ready=True,channels=[0,1],version='0.3.3')

    def new(self):
        return restore.Restore(self.host,self.data,os.getuid())

    def test_catalog(self):
        self.assertEqual(self.manager.info(self.box)['versions'],['0.3.1'])
        copy = self.host.parent/'v0.3.1'
        shutil.copytree(self.source,copy)
        self.assertEqual(len(self.new().choices),1)
        shutil.rmtree(copy)
        copy.symlink_to(self.source)
        (self.source/'radio.py').write_text('outro')
        self.assertEqual(self.new().choices,{})
        (self.source/'radio.py').write_text('radio.py')
        (self.source/'radio.py').chmod(0o666)
        self.assertEqual(self.new().choices,{})
        self.assertEqual(restore.catalog(self.host.parent,os.getuid()+1),{})

    def test_only_three_distinct_older(self):
        releases = {}
        for i in range(4):
            version = '0.2.'+str(9-i)
            path = self.host.parent/('v'+version)
            shutil.copytree(self.source,path)
            (path/'VERSION').write_text(version)
            releases[version] = restore.fingerprint(path)
        with patch.object(restore,'COMPATIBLE',releases):
            self.assertEqual(list(self.new().choices),list(releases)[:3])
            with self.assertRaises(ValueError):
                self.new().request(self.box,{'from':'0.3.3','version':'0.2.6'},Mock())

    @patch('restore.restart_service')
    @patch('restore.time.sleep')
    def test_backup_and_return(self,sleep,restart):
        for file in restore.DATABASES:
            with sqlite3.connect(self.data/file) as db:
                db.execute('CREATE TABLE registros(id INTEGER)')
                db.execute('INSERT INTO registros VALUES (42)')
        with patch('restore.probe',return_value=self.baseline):
            self.manager.prepare('0.3.1')
        restart.assert_called_once()
        for file in restore.DATABASES:
            for base in (self.data,self.data/'restore-backup'):
                with sqlite3.connect(base/file) as db:
                    self.assertEqual(db.execute('SELECT * FROM registros').fetchall(),[(42,)])
        other = self.new()
        with patch('restore.threading.Thread'):
            self.assertEqual(other.boot(),self.source)
        self.assertTrue(other.busy)
        with patch('restore.probe',return_value=dict(self.baseline,version='0.3.1')):
            other.verify(self.baseline)
        self.assertFalse(other.busy)
        self.assertFalse(other.info(self.box)['available'])
        self.assertEqual(other.info(self.box)['base'],'0.3.3')
        self.assertEqual(other.info(self.box)['versions'],[])
        with patch('restore.threading.Thread'):
            self.assertEqual(self.new().boot(),self.source)
        # Reinício durante um teste nunca prende o equipamento na versão antiga.
        self.assertEqual(self.new().boot(),self.host)

    @patch('restore.restart_service')
    def test_low_space_or_bad_database_aborts(self,restart):
        with patch('restore.shutil.disk_usage',return_value=Mock(free=1)):
            self.manager.prepare('0.3.1')
        self.assertIn('Espaço',self.manager.note)
        p = self.data/restore.DATABASES[0]
        p.write_bytes(b'dados invalidos')
        self.manager.prepare('0.3.1')
        self.assertEqual(p.read_bytes(),b'dados invalidos')
        self.assertFalse(self.manager.path.exists())
        restart.assert_not_called()

    @patch('restore.restart_service')
    def test_failed_channel_recovers_host(self,restart):
        self.manager.active = '0.3.1'
        with patch('restore.time.monotonic',side_effect=[0,1,55]), patch('restore.time.sleep'), \
                patch('restore.probe',return_value=dict(self.baseline,version='0.3.1',channels=[0])):
            self.manager.verify(self.baseline)
        restart.assert_called_once()
        self.assertEqual(self.new().boot(),self.host)
        self.assertIn('Falha',self.manager.history[0]['message'])

    def test_real_session_and_audit(self):
        rows = json.loads(Path('tests/dupla.json').read_text())
        app = monitor.Monitor(rows,lambda _:None,True,self.data/'local.json')
        app.viewers.change(dict(action='create',name='consulta',password='senha'))
        panel = self.manager.wrap(monitor.handler)(app,'admin',self.box)
        with monitor.ThreadingHTTPServer(('127.0.0.1',0),panel) as server:
            threading.Thread(target=server.serve_forever,args=(.02,),daemon=True).start()
            try:
                addr = server.server_address
                body = {'from':'0.3.3','version':'0.3.1'}
                def post(headers, data):
                    return call(addr,'/update/rollback',{'X-FM-Panel':'1',**headers},data)[0]
                self.assertEqual(post({},body),401)
                read = login(addr,'senha','consulta')
                self.assertEqual(post(read,body),403)
                self.assertEqual(call(addr,'/updates',read)[0],403)
                admin = login(addr,'admin')
                self.assertEqual(json.loads(call(addr,'/updates',admin)[2])['versions'],['0.3.1'])
                for request in ({},{'from':'0.3.0','version':'0.3.1'},dict(body,version='../0.3.1'),
                                dict(body,version='0.3.3'),dict(body,version='0.3.0')):
                    self.assertEqual(post(admin,request),400)
                with patch.object(self.manager,'prepare') as prepare:
                    self.assertEqual(post(admin,body),202)
                    self.assertEqual(post(admin,body),409)
                    prepare.assert_called_once_with('0.3.1')
                with sqlite3.connect(app.audit.path) as db:
                    self.assertIn(('Reversão','Solicitado','v0.3.3 → v0.3.1'),db.execute(
                        "SELECT action,result,detail FROM audit WHERE actor='fm'").fetchall())
            finally:
                server.shutdown()
