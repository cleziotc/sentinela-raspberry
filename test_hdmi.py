"""Teste do inicializador HDMI com sysfs fictício, sem servidor X ou hardware."""
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy import hdmi_control as video


class HDMI(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.drm = Path(t.name)

    def connector(self, name, state):
        folder = self.drm / name
        folder.mkdir(exist_ok=True)
        (folder / 'status').write_text(state + '\n')

    def render(self, check=True):
        return subprocess.run(['bash', 'deploy/screen.sh', '--config', self.drm,
                               'deploy/xorg.conf'], capture_output=True,
                              text=True, check=check, timeout=3)

    def test_card1_and_preserved_restrictions(self):
        self.connector('card0-HDMI-A-1', 'disconnected')
        self.connector('card1-HDMI-A-1', 'connected')
        out = self.render().stdout
        self.assertIn('Option "kmsdev" "/dev/dri/card1"', out)
        self.assertIn('Option "AutoAddGPU" "false"', out)
        self.assertIn('Option "AccelMethod" "none"', out)
        self.assertIn('Option "DontVTSwitch" "true"', out)
        self.assertIn('Option "AutoAddDevices" "false"', out)
        self.assertEqual(out.count('Section "Screen"'), 1)

    def test_number_changes_between_boots(self):
        self.connector('card0-HDMI-A-1', 'connected')
        self.assertIn('/dev/dri/card0', self.render().stdout)
        self.connector('card0-HDMI-A-1', 'disconnected')
        self.connector('card12-HDMI-A-2', 'connected')
        self.assertIn('/dev/dri/card12', self.render().stdout)

    def test_no_connected_hdmi(self):
        self.connector('card0-Composite-1', 'connected')
        self.connector('card1-HDMI-A-1', 'disconnected')
        result = self.render(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')


class Installation(unittest.TestCase):
    def test_initial_install_checks_access_before_committing(self):
        main = Path('scripts/install.sh').read_text()
        self.assertLess(main.index('bash scripts/install-hdmi.sh'),main.index('>"$etc/monitor.env"'))
        setup = Path('scripts/install-hdmi.sh').read_text()
        self.assertIn('systemctl enable --now sentinela-hdmi.socket',setup)
        self.assertIn('systemctl is-enabled --quiet sentinela-hdmi.socket',setup)
        self.assertIn('systemctl is-active --quiet sentinela-hdmi.socket',setup)
        self.assertIn('--reuid=monitor-rf --regid=monitor-rf',setup)
        self.assertIn('"$helpers/hdmi_control.py" check',setup)
        self.assertNotIn('sudo bash scripts/install-hdmi.sh',Path('admin.html').read_text())

    def test_control_self_check_does_not_touch_screen_or_reception(self):
        for state in ('loaded','not-found','masked'):
            source = io.TextIOWrapper(io.BytesIO(b'{"action":"check"}\n'))
            with patch('sys.stdin',source),patch('sys.stdout',io.StringIO()) as response, \
                    patch.object(video,'apply') as apply, \
                    patch.object(video.subprocess,'check_output',return_value=state+'\n') as show:
                video.control()
                self.assertEqual(json.loads(response.getvalue()),{'ready':state=='loaded'})
                self.assertEqual(show.call_args.args[0],['/usr/bin/systemctl','show','-p','LoadState','--value',video.UNIT])
                apply.assert_not_called()

    def test_probe_requires_positive_answer_and_unprivileged_user(self):
        with patch.object(video.socket,'socket') as factory,patch.object(video.os,'geteuid',return_value=900) as uid:
            client = factory.return_value.__enter__.return_value
            client.makefile.return_value = io.BytesIO(b'{"ready":true}\n')
            video.check_installation()
            client.connect.assert_called_once_with('/run/sentinela-hdmi.sock')
            client.sendall.assert_called_once_with(b'{"action":"check"}\n')
            for reply in [b'',b'{"ready":false}',b'{"ok":true}']:
                client.makefile.return_value = io.BytesIO(reply)
                with self.assertRaises(SystemExit):
                    video.check_installation()
            client.connect.side_effect=PermissionError()
            with self.assertRaises(SystemExit):
                video.check_installation()
            uid.return_value=0
            with self.assertRaises(SystemExit):
                video.check_installation()
