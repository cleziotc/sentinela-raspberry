import http.client
import io
import json
import hashlib
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import appliance
import monitor
from scripts import updater as u


class Panel(unittest.TestCase):
    @patch('appliance.subprocess.check_output')
    def test_cable_change(self, command):
        command.return_value = b'[{"flags":["UP"],"addr_info":[]}]'
        self.assertIsNone(appliance.address('eth0'))
        for ip in ['192.0.2.3','192.0.2.4']:
            command.return_value = json.dumps([{'flags':['LOWER_UP'],'addr_info':[{'scope':'global','local':ip}]}])
            self.assertEqual(appliance.address('eth0'),ip)
        command.side_effect = OSError()
        self.assertIsNone(appliance.address('eth0'))

    def test_header_health(self):
        channels = [dict(error=None, active={}, below={'rf':0}, m={'rf':-23}) for _ in range(2)]
        data = dict(box=dict(ready=True, ip='192.0.2.5'), live=True, channels=channels)
        indicator = lambda: appliance.panel_indicator(data)
        self.assertEqual(indicator(), dict(label='Ethernet OK - RF OK', level='ok'))
        channels[0]['below']['rf'] = .25
        self.assertEqual(indicator()['label'], 'Ethernet OK - RF baixa')
        channels[0]['active']['rf'] = 'RF baixa'
        self.assertEqual(indicator()['level'], 'bad')
        channels[1]['error'] = 'USB'
        self.assertEqual(indicator()['label'], 'Ethernet OK - RF indisponível')
        data['box']['ready'] = False
        self.assertIn('Sem Ethernet', indicator()['label'])
        data['live'] = False
        self.assertEqual(indicator()['label'], 'Simulação')

    def test_update_messages_for_installed_helper(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(appliance, 'STATUS', Path(folder)/'update.json'):
            box = appliance.Appliance('eth0',8443)
            original = dict(message='GitHub HTTP 404. Confira o repositório.', access=True,
                            history=[dict(message='GitHub HTTP 403.')],
                            notes='Melhorias em https://github.com/cleziotc/sentinela-raspberry e GitHub.')
            appliance.STATUS.write_text(json.dumps(original))
            result = box.update_info()
            self.assertNotRegex(json.dumps(result).lower(), 'github|cleziotc')
            self.assertNotIn('access', result)
            self.assertIn('HTTP 404', result['message'])
            self.assertIn('HTTP 403', result['history'][0]['message'])
            self.assertEqual(json.loads(appliance.STATUS.read_text()),original)

    def test_local_is_read_only(self):
        app = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()),print)
        box = appliance.Appliance('eth0',8443)
        box.ip='192.0.2.5'
        panel = monitor.handler(app,'',box,display=True)
        with monitor.ThreadingHTTPServer(('127.0.0.1',0),panel) as server:
            t = threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            try:
                for url in ['/','/state','/limits','/update/install','/update/rollback']:
                    c = http.client.HTTPConnection(*server.server_address, timeout=3)
                    read = url in ['/','/state']
                    c.request('GET' if read else 'POST',url,headers={'X-FM-Panel':'1'})
                    response=c.getresponse()
                    self.assertEqual(response.status,200 if read else 403)
                    body=response.read()
                    if url=='/':
                        self.assertIn(b'data-display="on"',body)
                    if url=='/state':
                        state=json.loads(body)['box']
                        self.assertEqual(state['ip'],box.ip)
                        self.assertTrue(state['display'])
                        self.assertNotIn('updates',state)
                        self.assertIsNone(box.last_frame)
                        c.request('GET','/state',headers={'X-FM-HDMI':'painted'})
                        c.getresponse().read()
                        self.assertIsNotNone(box.last_frame)
                    c.close()
            finally:
                server.shutdown()

    def test_only_known_actions(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(appliance,'REQUESTS',Path(folder)):
            box=appliance.Appliance('eth0',8443)
            with self.assertRaises(ValueError):
                box.request('../unexpected')
            box.request('check')
            self.assertTrue((Path(folder)/'check').exists())
            with self.assertRaises(FileExistsError):
                box.request('install')


class ReleaseNotice(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.status = self.root/'update.json'
        self.check = self.root/'check'
        paths = patch.multiple(appliance,REQUESTS=self.root,STATUS=self.status,VERSION='0.1.9')
        paths.start()
        self.addCleanup(paths.stop)
        self.box = appliance.Appliance('eth0',8443)
        self.box.next_check = 60

    def poll(self, tick):
        with patch('appliance.time.monotonic',return_value=tick), patch('appliance.time.time',return_value=1700000000+tick):
            self.box.poll_release()

    def test_scheduler_shared_by_all_screens(self):
        self.poll(61)
        self.assertFalse(self.check.exists())
        self.box.ready = True
        self.poll(59)
        self.assertFalse(self.check.exists())
        self.poll(60)
        self.assertEqual(list(self.root.iterdir()),[self.check])
        self.check.unlink()
        self.status.write_text(json.dumps(dict(available=True,latest='v0.1.10',checked=1700000061,
                                               notes='Privado',history=[],access=True)))
        self.poll(63)
        for display in (True,False):
            state = self.box.info(display)
            self.assertEqual(state['update_tag'],'v0.1.10')
            self.assertTrue({'access','notes','history'}.isdisjoint(state))
        self.poll(60+6*3600)
        self.assertFalse(self.check.exists())
        self.poll(61+6*3600)
        self.assertTrue(self.check.exists())

    def test_busy_and_retry_after_outage(self):
        self.box.ready = True
        self.status.write_text('{"busy":true}')
        self.poll(90)
        self.assertFalse(self.check.exists())
        self.status.write_text('{"message":"Sem acesso"}')
        self.poll(93)
        self.assertTrue(self.check.exists())
        self.check.unlink()
        self.status.write_text('{')
        self.poll(120)
        self.assertIsNone(self.box.update_tag)
        self.assertFalse(self.check.exists())
        self.poll(93+3600)
        self.assertTrue(self.check.exists())

    def test_pending_action_has_priority(self):
        self.box.ready = True
        self.box.request('rollback')
        self.poll(70)
        self.assertFalse(self.check.exists())

    def test_version_comparison_and_notice_removal(self):
        for tag,available,expected in [('v0.1.10',True,'v0.1.10'),('v0.1.9',True,None),
                                       ('v0.1.8',True,None),('v1.0.0',False,None),
                                       ('v0.2.0-beta',True,None),('<img>',True,None)]:
            self.status.write_text(json.dumps(dict(latest=tag,available=available)))
            self.poll(10)
            self.assertEqual(self.box.update_tag,expected)


class Updates(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.app=Path(temp.name)
        mock=patch.object(u,'APP',self.app)
        mock.start()
        self.addCleanup(mock.stop)
        self.old=self.app/'releases/v0.2.0'
        self.old.mkdir(parents=True)
        (self.old/'VERSION').write_text('0.2.0')
        u.link('current',self.old)

    def package(self, extra=None):
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w:gz') as archive:
            for path in list(u.FILES)+([extra] if extra else []):
                item=tarfile.TarInfo(path)
                raw=b'0.3.0' if path=='VERSION' else b'# test'
                item.size=len(raw)
                archive.addfile(item,io.BytesIO(raw))
        raw=data.getvalue()
        return raw,hashlib.sha256(raw).hexdigest().encode()

    def test_reject_bad_artifact(self):
        raw,digest=self.package()
        with self.assertRaises(ValueError):
            u.stage('v0.3.0',raw+b'x',digest)
        with self.assertRaises(ValueError):
            u.stage('v0.3.0',*self.package('../exterior'))
        with self.assertRaises(ValueError):
            u.stage('v0.4.0',raw,digest)
        self.assertEqual((self.app/'current').resolve(),self.old)

    @patch('scripts.updater.probe',return_value=('0.2.0',{0,1},True))
    @patch('scripts.updater.restart')
    def test_update_and_manual_rollback(self,restart,probe):
        target=u.stage('v0.3.0',*self.package())
        u.swap(target)
        self.assertEqual((self.app/'previous').resolve(),self.old)
        self.assertEqual((self.app/'current').resolve(),target)
        u.run('rollback')
        self.assertEqual((self.app/'current').resolve(),self.old)
        self.assertEqual((self.app/'previous').resolve(),target)

    @patch('scripts.updater.probe',return_value=('0.2.0',{0,1},True))
    @patch('scripts.updater.restart',side_effect=[RuntimeError(),None])
    def test_auto_restore(self,restart,probe):
        result=u.swap(u.stage('v0.3.0',*self.package()))
        self.assertIn('restaurada',result)
        self.assertEqual((self.app/'current').resolve(),self.old)
        self.assertEqual(restart.call_count,2)

    def test_version_order(self):
        self.assertTrue(u.newer('v0.3.0','0.3.0-alpha.1'))
        self.assertFalse(u.newer('v0.3.0','0.3.0'))
        self.assertFalse(u.newer('v0.3.0','0.10.0'))
        with self.assertRaises(ValueError):
            u.stable('v0.3.0-alpha.1')

    @patch('scripts.updater.github')
    def test_changed_release_requires_review(self, github):
        github.return_value={'tag_name':'v0.4.0','body':'versão 4','assets':[
            {'name':'sentinela-raspberry-v0.4.0.tar.gz'+suffix,'id':n,'state':'uploaded'}
            for n,suffix in enumerate(['','.sha256'])]}
        u.run('install','v0.3.0')
        self.assertEqual(github.call_count,1)
        self.assertEqual((self.app/'current').resolve(),self.old)
        self.assertTrue(json.loads((self.app/'update.json').read_text())['available'])
