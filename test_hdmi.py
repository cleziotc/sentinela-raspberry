"""Teste do inicializador HDMI com sysfs fictício, sem servidor X ou hardware."""
import subprocess
import tempfile
import unittest
from pathlib import Path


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
