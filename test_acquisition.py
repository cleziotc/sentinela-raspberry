import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from acquisition import Acquisition
import radio
from scripts import updater


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.a = Acquisition(1000, 250)

    @patch('acquisition.time.monotonic')
    def test_start_retry_recovery(self, clock):
        clock.return_value = 0
        a = self.a
        a.interrupted(OSError('detalhe interno'))
        self.assertEqual(a.snapshot()['reason'], 'Falha na captura')
        self.assertEqual(a.snapshot()['gaps'], 0)
        a.received(os.getpid(), None)
        self.assertIsNone(a.snapshot()['reason'])
        clock.return_value = 2
        a.interrupted(TimeoutError('SDR sem dados'))
        clock.return_value = 5
        a.interrupted(OSError('Sem receptor na porta vinculada'))
        gap = a.snapshot()
        self.assertEqual(gap['missing'], 4750)
        self.assertEqual(gap['reason'], 'SDR sem dados')
        self.assertFalse(gap['receiving'])
        clock.return_value = 8.25
        a.received(os.getpid(), None)
        clock.return_value = 8.5
        a.received(os.getpid(), None)
        current = a.snapshot()
        self.assertEqual(current['gaps'], 1)
        self.assertEqual(current['blocks'], 3)
        self.assertEqual(current['last_gap'], gap['last_gap'])
        self.assertEqual(current['missing'], 8000)
        self.assertTrue(current['receiving'])
        a.interrupted(OSError())
        clock.return_value = 9
        self.assertEqual(a.snapshot()['missing'], 8250)
        self.assertEqual(a.snapshot()['gaps'], 2)

    @patch('acquisition.time.monotonic')
    def test_cpu_and_stale_reading(self, clock):
        with patch.object(self.a, '_cpu_time', side_effect=[1, 1.25, 40, None]):
            clock.return_value = 0
            self.a.received(1, None)
            self.assertIsNone(self.a.snapshot()['cpu'])
            clock.return_value = 2
            self.a.received(1, None)
            self.assertEqual(self.a.snapshot()['cpu'], 12.5)
            clock.return_value = 6
            self.assertIsNone(self.a.snapshot()['cpu'])
            self.assertFalse(self.a.snapshot()['receiving'])
            self.a.interrupted(OSError())
            self.a.received(2, None)
            self.assertIsNone(self.a.snapshot()['cpu'])
            clock.return_value = 9
            self.a.received(2, None)
            self.assertIsNone(self.a.snapshot()['cpu'])

    def test_incomplete_block(self):
        r, w = os.pipe()
        try:
            os.write(w, b'12345')
            os.close(w)
            with self.assertRaises(OSError) as error:
                radio.read_block(r)
            self.a.interrupted(error.exception)
            self.assertEqual(self.a.snapshot()['discarded'], 2)
            self.assertEqual(self.a.snapshot()['missing'], 0)
        finally:
            os.close(r)

    def test_panel_package_standalone(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'scripts').mkdir()
            (root/'releases').mkdir()
            for filename in updater.FILES | {'rds.py','rds2.py','modulation.py','modulacao.html','restore.py','acquisition.py','scripts/package.sh','scripts/bundle.py'}:
                shutil.copy(filename,root/filename)
            subprocess.run(['bash','scripts/package.sh'],cwd=root,check=True)
            package, = (root/'dist').glob('*.tar.gz')
            checksum = package.with_suffix('.gz.sha256').read_bytes()
            with patch.object(updater,'APP',root):
                target = updater.stage('v'+(root/'VERSION').read_text().strip(),package.read_bytes(),checksum)
            self.assertEqual({f.name for f in target.iterdir()},updater.FILES)
            code = """import sys
sys.path.insert(0, '.')
import radio, monitor
assert radio.Acquisition.__module__ == 'radio'
assert radio.RDSDecoder.__module__ == 'radio'
assert radio.inspect(radio.synthetic())['rf'] > -20
assert radio.ModulationMeter.__module__ == 'radio'
assert radio.inspect(radio.synthetic())['mpx']['positive'] > 40
assert monitor.handler(monitor.Monitor(__import__('json').loads(open('presets.json').read()),print),'test')
"""
            subprocess.run([sys.executable,'-I','-c',code],cwd=target,check=True)
