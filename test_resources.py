import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import appliance


class Resources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def test_cpu_aggregate_and_guest(self):
        stat = self.path/'stat'
        stat.write_text('cpu 100 0 5 400 10 1 3 0 5 2\ncpu0 20 0 1 123 5 0 2 0 2 0\n')
        first = appliance.cpu_times(stat)
        self.assertEqual(first, (100,0,5,400,10,1,3,0))
        stat.write_text('cpu 115 0 10 460 25 3 6 0 10 3\n')
        second = appliance.cpu_times(stat)
        self.assertEqual(appliance.cpu_percent(first, second), 25)
        for left,right in [(first,first),(second,first),(first,None),(None,second)]:
            self.assertIsNone(appliance.cpu_percent(left,right))
        stat.write_text('cpu broken')
        self.assertIsNone(appliance.cpu_times(stat))
        stat.unlink()
        self.assertIsNone(appliance.cpu_times(stat))

    def test_shared_samples_and_expiry(self):
        meter = appliance.Resources(self.path)
        with patch('appliance.ram_percent',return_value=61.2), patch('appliance.cpu_times',side_effect=[(1,)*8,(1,1,1,101,1,1,1,1),
                                                     (101,1,1,101,1,1,1,1),None]), \
                patch('appliance.card_usage',side_effect=[dict(used=3,total=8),None]) as card, \
                patch('appliance.time.monotonic',return_value=100) as clock:
            meter.sample(100)
            self.assertEqual(meter.info(),dict(cpu_pct=None,ram_pct=61.2,card_pct=37.5))
            clock.return_value=102
            meter.sample(102)
            self.assertEqual(meter.info()['cpu_pct'],0)
            clock.return_value=104
            meter.sample(104)
            self.assertEqual(meter.info()['cpu_pct'],100)
            card.assert_called_once_with(self.path)
            clock.return_value=160
            self.assertIsNone(meter.info())
            meter.sample(160)
            self.assertEqual(meter.info(),dict(cpu_pct=None,ram_pct=61.2,card_pct=None))
            self.assertEqual(card.call_count,2)

    def test_hdmi_service_and_actual_frames_are_independent(self):
        for port, state in [('card1-HDMI-A-1','connected'),('card1-HDMI-A-2','disconnected'),
                            ('card0-DP-1','connected')]:
            (self.path/port).mkdir()
            (self.path/port/'status').write_text(state+'\n')
        unit = 'LoadState=loaded\nUnitFileState=disabled\nActiveState=inactive\nSubState=dead\n'
        with patch('appliance.subprocess.check_output',return_value=unit) as command, \
                patch('appliance.time.monotonic',return_value=100):
            status = appliance.hdmi_status(None,self.path)
            self.assertEqual(status['ports'],['card1-HDMI-A-1'])
            self.assertEqual(status['startup'],'disabled')
            self.assertEqual(status['active'],'inactive')
            self.assertFalse(status['rendering'])
            self.assertEqual(command.call_args.args[0][:2],['systemctl','show'])
            command.return_value='ActiveState=active\n'
            self.assertFalse(appliance.hdmi_status(90,self.path)['rendering'])
            self.assertTrue(appliance.hdmi_status(99,self.path)['rendering'])
            command.side_effect=OSError()
            self.assertIsNone(appliance.hdmi_status(None,self.path)['active'])
