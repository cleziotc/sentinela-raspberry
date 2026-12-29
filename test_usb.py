"""Receptores com números de série idênticos nos dois controladores do Pi."""
import ctypes
import os
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import monitor
import radio
import usb_radio


class Portas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.bus = self.root / 'devices'
        self.bus.mkdir()
        mock = patch.object(usb_radio, 'USB_SYS', self.bus)
        mock.start()
        self.addCleanup(mock.stop)
        self.ports = [self.connect(bus, chain, 10+i)
                      for i, (bus, chain) in enumerate([(1,'1'),(1,'2'),(3,'1'),(3,'2')])]
        self.config = self.root / 'local.json'
        self.config.write_bytes(Path('presets.json').read_bytes())
        self.events = []
        self.app = self.start()
        self.settings = [dict(monitor.receiver(r), enabled=True, port=p)
                         for r,p in zip(self.app.rows,self.ports)]

    def start(self):
        return monitor.Monitor(json.loads(self.config.read_text()), self.events.append,
                               live=True, config=self.config)

    def connect(self, bus, chain, number, controller=None):
        name = f'{bus}-{chain}'
        controller = controller or bus
        device = self.root / f'{controller}.usb' / f'xhci-hcd.{bus}.auto' / f'usb{bus}' / name
        device.mkdir(parents=True, exist_ok=True)
        for key,value in dict(busnum=bus, devnum=number, idVendor='0bda',
                              idProduct='2838', devpath=chain, serial='00000001').items():
            (device/key).write_text(str(value))
        (self.bus/name).symlink_to(device)
        return next(k for k,d in usb_radio.inventory().items() if d['path']==name)

    def test_four_distinct_persist_and_disabled_slot(self):
        self.assertEqual(len(set(self.ports)), 4)
        self.assertFalse(any(r['enabled'] for r in self.app.rows))
        self.assertEqual(self.app.receivers(self.settings),[1,2,3,4])
        self.settings[2]['enabled'] = False
        self.assertEqual(self.app.receivers(self.settings),[3])
        self.assertEqual(self.start().rows, self.app.rows)
        self.assertNotIn('Emissora 03',self.app.command('/status'))
        self.assertIn('Emissora 04',self.app.command('/status'))
        with self.assertRaises(ValueError):
            radio.command(self.app.rows[2])

    def test_reject_duplicates_invalid_or_absent_atomically(self):
        for key in ['', self.ports[0], '0', '00000001','1-2','ffffffffffff:1']:
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.app.receivers(self.settings[:3]+[dict(self.settings[3],port=key)])
        self.assertFalse(self.app.rf_path.exists())
        with self.assertRaises(ValueError):
            monitor.validate(self.app.rows+[self.app.rows[0]])

    def test_usb_reconnected_after_reboot_or_via_hub(self):
        (self.bus/'1-1').unlink()
        self.assertEqual(self.connect(5,'1',99,controller=1),self.ports[0])
        self.assertNotIn(self.connect(5,'1.3',103,controller=1),self.ports)
        self.assertEqual(usb_radio.inventory()[self.ports[0]]['node'],'/dev/bus/usb/005/099')

    def test_missing_port_never_claims_survivor_even_when_index_zero(self):
        self.app.receivers(self.settings)
        for removed in ('1-1','1-2','3-1'):
            (self.bus/removed).unlink()
        node = '/dev/bus/usb/003/013'
        with patch('usb_radio.usb_order',return_value=[node]):
            for port in self.ports[:3]:
                with self.assertRaises(OSError):
                    usb_radio.target(port)
            self.assertEqual(usb_radio.target(self.ports[3]),(0,node))
        self.assertEqual(self.start().rows,self.app.rows)
        self.assertEqual(self.app.receivers(self.settings),[])

    def test_order_reversed_and_wrong_fd_before_tuning(self):
        nodes = [usb_radio.inventory()[k]['node'] for k in self.ports]
        lib = MagicMock()
        def opened(out,index):
            self.assertEqual(index,3)
            ctypes.cast(out,ctypes.POINTER(ctypes.c_void_p))[0]=42
            return 0
        lib.rtlsdr_open.side_effect = opened
        with patch('usb_radio.usb_order',return_value=nodes[::-1]), \
                patch('ctypes.CDLL',return_value=lib), \
                patch('usb_radio.opened_nodes',return_value={nodes[2]}), self.assertRaises(OSError):
            usb_radio.capture(self.ports[0],88044000,1024000,32.8,0)
        lib.rtlsdr_set_center_freq.assert_not_called()
        lib.rtlsdr_read_async.assert_not_called()
        lib.rtlsdr_close.assert_called_once()

    def test_disconnect_during_open_is_rejected(self):
        node = usb_radio.inventory()[self.ports[1]]['node']
        with patch('usb_radio.opened_nodes',return_value={node}):
            usb_radio.verify(self.ports[1],node)
            (self.bus/'1-2'/'devnum').write_text('44')
            with self.assertRaises(OSError):
                usb_radio.verify(self.ports[1],node)

    def test_loss_and_return_on_fourth_channel(self):
        self.app.receivers(self.settings)
        sample = dict(rf=-20, clip=0, pilot=-23, audio=-10, rds=-31)
        for c in self.app.channels[:3]:
            c.update(sample)
        (self.bus/'3-2').unlink()
        self.app.channels[3].acquisition.received(os.getpid(), None)
        def recovered(preset, audio, acquisition):
            acquisition.received(os.getpid(), audio)
            yield sample
            raise KeyboardInterrupt
        waits=[]
        def wait(_):
            waits.append(1)
            if len(waits)==2:
                self.connect(3,'2',42)
        with patch('radio.stream',side_effect=recovered) as stream, \
                patch('monitor.time.sleep',side_effect=wait), self.assertRaises(KeyboardInterrupt):
            monitor.worker(self.app, 3)
        self.assertEqual(stream.call_count,1)
        self.assertEqual(stream.call_args.args[0]['port'], self.ports[3])
        self.assertEqual(len(self.events),2)
        self.assertIn(self.ports[3], self.events[0])
        self.assertIn('NORMALIZADO', self.events[1])
        self.assertTrue(all(c.m and not c.error for c in self.app.channels))
        health = [c['acquisition'] for c in self.app.state()['channels']]
        self.assertEqual([a['gaps'] for a in health], [0,0,0,1])
        self.assertTrue(health[3]['receiving'])
        refs = monitor.station_keys(self.app.rows)
        view = self.app.state(web=True, scope=refs[:3])
        self.assertEqual([c['acquisition']['gaps'] for c in view['channels']], [0,0,0])


class LibUSB(unittest.TestCase):
    def test_library_order_skips_hub_and_ble(self):
        lib = MagicMock()
        ptr = ctypes.c_void_p
        table = (ptr * 4)(2, 62, 4, 60)
        def devices(ctx, out):
            ctypes.cast(out, ctypes.POINTER(ctypes.POINTER(ptr)))[0] = table
            return 4
        def descriptor(dev, data):
            desc = ctypes.cast(data,ctypes.POINTER(usb_radio._Descriptor)).contents
            desc.vendor, desc.product = (0x0bda,0x2838) if dev.value>=60 else (0x1a40,0x0101)
            return 0
        lib.libusb_init.return_value = 0
        lib.libusb_get_device_list.side_effect = devices
        lib.libusb_get_device_descriptor.side_effect = descriptor
        lib.libusb_get_bus_number.return_value = 1
        lib.libusb_get_device_address.side_effect = lambda d: d.value
        with patch('ctypes.CDLL', return_value=lib):
            self.assertEqual(usb_radio.usb_order(), ['/dev/bus/usb/001/062','/dev/bus/usb/001/060'])
        lib.libusb_exit.assert_called_once()
        lib.libusb_free_device_list.assert_called_once()
