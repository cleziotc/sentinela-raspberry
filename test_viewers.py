"""Perfis de acesso pelo servidor HTTP real, com dados temporários."""
from test_sessions import login
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import appliance
import monitor
import radio


class Access(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name)/'local.json'
        self.store = self.config.with_suffix('.viewers.json')
        self.rows = json.loads(Path('tests/dupla.json').read_text())
        self.admin = 'fm:chave-do-administrador'
        self.viewer = 'plantao:7'
        self.app = monitor.Monitor(self.rows, lambda _: None, True, self.config)
        self.box = appliance.Appliance('eth0', 8443)
        self.box.request = Mock()
        self.tokens = {}
        self.web = self.server()

    def server(self, display=False, password='chave-do-administrador'):
        panel = monitor.handler(self.app, password, self.box, display=display)
        server = monitor.ThreadingHTTPServer(('127.0.0.1', 0), panel)
        threading.Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address

    def request(self, path, user=None, body=None, status=200, addr=None, header=True, stream=False):
        conn = http.client.HTTPConnection(*(addr or self.web), timeout=5)
        self.addCleanup(conn.close)
        auth = self.admin if user is None else user
        headers = {}
        if not addr:
            key = (self.web,auth)
            if key not in self.tokens:
                name, _, secret = auth.partition(':')
                if status == 401:
                    login(self.web,secret,name,expect=401)
                else:
                    self.tokens[key] = login(self.web,secret,name)
            headers.update(self.tokens.get(key,{}))
        if header:
            headers['X-FM-Panel'] = '1'
        conn.request('GET' if body is None else 'POST', path,
                     None if body is None else json.dumps(body), headers=headers)
        res = conn.getresponse()
        self.assertEqual(res.status, status, path)
        if stream:
            self.addCleanup(res.close)
            return res
        data = res.read()
        conn.close()
        return data

    def create(self):
        self.assertEqual(json.loads(self.request('/viewers', body=dict(
            action='create', name='plantao', password='7'))), {'viewers':['plantao']})

    def test_access_matrix(self):
        self.create()
        self.app.history = Mock(readers=threading.Semaphore(1))
        self.app.history.read.return_value = dict(rows=[])
        for path in ('/', '/logs', '/analiticos'):
            self.assertIn(b'data-viewer="on"', self.request(path, self.viewer))
            self.assertNotIn(b'data-viewer="on"', self.request(path))
        for path in ('/thermal', '/api/logs?kind=fault', '/api/series?hours=24'):
            self.request(path, self.viewer)
        state = json.loads(self.request('/state', self.viewer))
        self.assertTrue(state['read_only'] and state['can_listen'])
        self.assertNotIn('viewers', state)
        self.assertFalse(json.loads(self.request('/state'))['read_only'])
        for path in ('/configuracoes','/atualizacoes','/settings','/updates','/viewers','/settings?x=1','/settings/storage','/settings/hdmi'):
            self.request(path, self.viewer, status=403)
        for path in ('/settings/hdmi','/limits','/receivers','/telegram','/telegram/test','/update/check',
                     '/update/install','/update/rollback','/viewers','/unknown'):
            self.request(path, self.viewer, {'action':'remove','name':'plantao'}, status=403)
        self.box.request.assert_not_called()
        self.request('/update/check', body={}, status=202)
        self.box.request.assert_called_once_with('check')
        self.request('/settings')
        self.request('/state', 'plantao:8', status=401)
        self.request('/state', 'fm:7', status=401)
        self.request('/state', self.viewer)

    def test_persistence_reset_remove(self):
        self.create()
        self.request('/state', self.viewer)
        saved = self.store.read_text()
        self.assertNotIn('password', saved)
        self.assertEqual(self.store.stat().st_mode & 0o777, 0o600)
        self.app = monitor.Monitor(self.rows, lambda _: None, True, self.config)
        self.web = self.server()
        self.request('/state', self.viewer)
        with patch.object(self.app.viewers, 'derive', side_effect=AssertionError):
            self.request('/state', self.viewer)
        new = 'rádio: 1!'
        reset = dict(action='reset', name='plantao', password=new)
        self.request('/viewers', body=reset, status=403, header=False)
        self.request('/viewers', body=reset)
        self.request('/state', self.viewer, status=401)
        self.request('/state', 'plantao:'+new)
        self.assertNotIn(new, self.store.read_text())
        settings = json.loads(self.request('/settings'))
        self.assertEqual(settings['viewers'], ['plantao'])
        self.assertNotIn(json.loads(self.store.read_text())['plantao']['hash'], json.dumps(settings))
        self.request('/viewers', body=dict(action='remove', name='plantao'))
        self.request('/state', 'plantao:'+new, status=401)
        self.assertEqual(json.loads(self.store.read_text()), {})
        self.request('/state')

    def test_reject_invalid_changes(self):
        self.create()
        for name in ('fm', 'FM', '', 'fm:x', '<a>', 'PLANTAO', 'plantao', 1):
            self.request('/viewers', body=dict(action='create',name=name,password='a'), status=400)
        for data in [None, [], dict(action='reset',name='plantao',password=''),
                     dict(action='reset',name='fm',password='1'), dict(action='remove',name='fm'),
                     dict(action='create',name='visitante',password='a',admin=True),
                     dict(action='reset',name='teste',password='a')]:
            self.request('/viewers', body=data if data is not None else False, status=400)
        with patch('monitor.write_json', side_effect=OSError()):
            self.request('/viewers', body=dict(action='remove',name='plantao'), status=500)
        self.request('/state', self.viewer)
        self.assertEqual(self.app.viewers.names(), ['plantao'])

    def test_separate_users_and_temporary_limit(self):
        self.create()
        self.request('/viewers', body=dict(action='create', name='técnica', password='7'))
        data = json.loads(self.store.read_text())
        self.assertNotEqual(data['plantao']['hash'], data['técnica']['hash'])
        self.request('/state', 'técnica:7')
        with patch.object(self.app.viewers, 'derive', return_value='0'*64) as derive:
            self.request('/settings')
            for _ in range(6):
                login(self.web,'errada','plantao',expect=401)
            login(self.web,'errada','plantao',expect=429)
            self.assertEqual(derive.call_count, 6)
            self.request('/state', 'técnica:7')
            self.request('/settings')
        with patch('monitor.time.monotonic',return_value=monitor.time.monotonic()+31):
            self.request('/state', self.viewer)
        self.request('/viewers', body=dict(action='remove',name='plantao'))
        self.request('/state', 'técnica:7')

    def test_display_and_unauthenticated_mode(self):
        self.create()
        for display in (True,False):
            addr = self.server(display, '')
            self.request('/viewers', self.viewer, dict(action='remove',name='plantao'), 403, addr)
            if display:
                self.request('/settings', self.viewer, status=404, addr=addr)
                self.assertNotIn('read_only', json.loads(self.request('/state', addr=addr)))
        self.request('/state', self.viewer)

    def test_stops_existing_audio(self):
        self.create()
        c = self.app.channels[0]
        self.addCleanup(c.audio.stop)
        raw = radio.synthetic()
        c.update(radio.inspect(raw))
        res = self.request('/api/audio/1', self.viewer, stream=True)
        radio.inspect(raw, c.audio)
        self.assertEqual(len(res.read(16000)), 16000)
        self.request('/viewers', body=dict(action='remove',name='plantao'))
        radio.inspect(raw, c.audio)
        self.assertEqual(res.read(), b'')
        self.request('/api/audio/1', self.viewer, status=401)

    def test_corrupted_store_leaves_admin_and_acquisition_available(self):
        self.store.write_text('invalid')
        self.app = monitor.Monitor(self.rows, lambda _: None, True, self.config)
        self.web = self.server()
        self.assertIsNone(json.loads(self.request('/settings'))['viewers'])
        self.request('/state', self.viewer, status=401)
        self.request('/viewers', body=dict(action='create',name='novo',password='1'), status=400)
        self.assertEqual(self.store.read_text(), 'invalid')
