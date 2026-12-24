"""Regressões da coleta do sistema e do controle dedicado de vídeo."""
from contextlib import ExitStack
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import call, patch

import appliance
from deploy import hdmi_control as video


class SystemSeries(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root/'history.sqlite'
        self.h = appliance.History(self.path)
        self.now = 1800000000

    def test_available_memory_includes_reclaimable_pages(self):
        mem = self.root/'meminfo'
        self.assertIsNone(appliance.ram_percent(mem))
        mem.write_text('MemTotal: 4000 kB\nMemFree: 5 kB\nMemAvailable: 2500 kB\n')
        self.assertEqual(appliance.ram_percent(mem),37.5)
        for bad in ['abc','4001','-1','']:
            mem.write_text('MemTotal: 4000 kB\nMemAvailable: '+bad+'\n')
            self.assertIsNone(appliance.ram_percent(mem))

    def sample(self, seconds, values):
        now = self.now + seconds
        with patch('appliance.time.time',return_value=now):
            self.h.append_system(*values)
        self.h.collect(self.h.queue.get_nowait())
        self.h.flush(now)

    def test_system_without_rf_weighted_buckets_gaps_and_retention(self):
        self.sample(0,(None,40,25))
        self.sample(2,(20,50,None))
        self.sample(4,(60,60,None))
        self.h = appliance.History(self.path)
        self.sample(120,(10,30,26))
        data = self.h.read('/api/series',{'hours':1},self.now+120)
        self.assertEqual(data['stations'],[])
        self.assertEqual(data['rows'],[])
        self.assertEqual(data['system'],[('card',57,25,25,25),('card',59,26,26,26),
            ('cpu',57,20,40,60),('cpu',59,10,10,10),('ram',57,40,50,60),('ram',59,30,30,30)])
        for hours in (168,720,2160):
            data = self.h.read('/api/series',{'hours':hours,'station':77},self.now+120)
            self.assertEqual([row[2:] for row in data['system'] if row[0]=='cpu'],[(10,30,60)])
        self.h.flush(self.now+91*86400)
        self.assertFalse(self.h.read('/api/series',{},self.now+120)['system'])

    def test_no_extrapolated_card_or_cpu_samples(self):
        r = appliance.Resources(self.root)
        with patch('appliance.cpu_times',return_value=None),patch('appliance.ram_percent',return_value=38), \
                patch('appliance.card_usage',return_value=dict(used=4,total=8)):
            r.sample(10,self.h)
            r.sample(12,self.h)
        self.assertEqual(self.h.queue.get()[4],(None,38,50))
        self.assertEqual(self.h.queue.get()[4],(None,38,None))


class Video(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        self.root = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        self.port = self.root/'card3-HDMI-A-2'
        self.port.mkdir()
        (self.port/'status').write_text('connected\n')
        (self.port/'modes').write_text('1920x1080\n1920x1080\n800x600\ninvalid\n')
        (self.port/'edid').write_bytes(bytes(54)+b'\0\0\0\xfc\0Monitor 2\n   '+bytes(56))
        self.file = self.root/'output'
        self.sock = self.root/'control.sock'
        for mod,name,obj in [(video,'CONFIG',self.file),(video,'DRM',self.root),
                             (appliance,'HDMI_SOCKET',self.sock),(appliance,'HDMI_CONFIG',self.file)]:
            ctx.enter_context(patch.object(mod,name,obj))
        self.system = ctx.enter_context(patch.object(video,'system'))
        self.desktop = ctx.enter_context(patch.object(video,'desktop_running',return_value=False))
        self.req = dict(enabled=True,port='HDMI-A-2',mode='1920x1080')

    def test_port_mode_validation_and_persistence(self):
        self.assertEqual(appliance.hdmi_monitors(self.root),[dict(port='HDMI-A-2',
            path='card3-HDMI-A-2',name='Monitor 2',modes=['1920x1080','800x600'])])
        video.apply(self.req)
        self.assertEqual(self.system.call_args_list,[call('enable'),call('--no-block','restart')])
        self.assertEqual(self.file.read_text(),'HDMI-A-2 1920x1080\n')
        self.port.rename(self.root/'card0-HDMI-A-2')
        self.assertEqual(video.connector('HDMI-A-2','auto').name,'card0-HDMI-A-2')
        (self.root/'card0-HDMI-A-2/status').write_text('disconnected\n')
        video.apply(dict(enabled=False,port='',mode=''))
        self.system.assert_called_with('--no-block','disable','--now')
        self.assertEqual(self.file.read_text(),'HDMI-A-2 1920x1080\n')

    def test_helper_and_api_reject_invalid_input(self):
        for changes in [dict(port='HDMI-A-1'),dict(mode='3840x2160'),dict(mode='--off'),
                        dict(port='../../any'),dict(unit='other'),dict(enabled=1)]:
            req = dict(self.req,**changes)
            with self.assertRaises(ValueError):
                video.apply(req)
            with self.assertRaises(ValueError):
                appliance.set_hdmi(req,self.root)
        self.desktop.return_value=True
        with self.assertRaises(ValueError):
            video.apply(self.req)
        self.system.assert_not_called()
        self.assertFalse(self.file.exists())

    def test_rollback_settings_when_control_fails(self):
        self.file.write_text('HDMI-A-2 auto\n')
        self.system.side_effect=subprocess.CalledProcessError(1,'systemctl')
        with self.assertRaises(subprocess.CalledProcessError):
            video.apply(self.req)
        self.assertEqual(self.file.read_text(),'HDMI-A-2 auto\n')

    def test_wire_protocol(self):
        try:
            listener = socket.socket(socket.AF_UNIX)
        except PermissionError:
            # Em ambientes que proíbem sockets, exercitar o mesmo protocolo por memória.
            import io
            with patch('appliance.socket.socket') as factory:
                client = factory.return_value.__enter__.return_value
                client.makefile.return_value = io.BytesIO(b'{"ok":true}\n')
                self.assertTrue(appliance.set_hdmi(self.req,self.root)['ok'])
                raw = client.sendall.call_args.args[0]
                with patch('sys.stdin',io.TextIOWrapper(io.BytesIO(raw))), patch('sys.stdout',io.StringIO()) as output:
                    video.control()
                    self.assertEqual(json.loads(output.getvalue()),{'ok':True})
                self.assertTrue(self.file.exists())
            return
        with listener:
            listener.bind(str(self.sock))
            listener.listen()
            def receive():
                conn,_ = listener.accept()
                with conn,conn.makefile('rb') as f:
                    request=json.loads(f.readline())
                    video.apply(request)
                    conn.sendall(b'{"ok":true}\n')
            thread=threading.Thread(target=receive,daemon=True)
            thread.start()
            self.assertTrue(appliance.set_hdmi(self.req,self.root)['ok'])
            thread.join(2)
            self.assertFalse(thread.is_alive())
            self.assertTrue(self.file.exists())

    def test_select_only_one_output_and_refuse_wrong_identifier(self):
        query='HDMI-1 connected primary\n  CONNECTOR_ID: 70\nHDMI-2 connected\n  CONNECTOR_ID: 67\n'
        args=video.xrandr_args(query,'HDMI-A-2','1920x1080','70')
        self.assertEqual(args[2],'HDMI-1')
        self.assertEqual(args[-5:],['--mode','1920x1080','--output','HDMI-2','--off'])
        self.assertEqual(video.xrandr_args(query,'HDMI-A-2','auto',None)[2],'HDMI-2')
        with self.assertRaises(ValueError):
            video.xrandr_args(query,'HDMI-A-2','auto','105')
