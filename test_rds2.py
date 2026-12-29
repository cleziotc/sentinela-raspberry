"""Bancada RDS2 com quatro fluxos simultâneos, sem receptores externos."""
import base64
import binascii
import struct
import unittest
import zlib

from test_rds import composite, group, modulate, np, radio, station


def png():
    def chunk(name,data):
        return struct.pack('>I',len(data))+name+data+struct.pack('>I',binascii.crc32(name+data))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))
            +chunk(b'IDAT',zlib.compress(b'\0\0\xff\xdd'))+chunk(b'IEND',b''))


def transfer(blob,pipe=3,aid=0xff7f,crc=True):
    yield 0x8000+pipe,aid,0x800 if crc else 0,len(blob)
    if crc:
        yield 0x8000+pipe,aid,0x1000,binascii.crc_hqx(blob,65535)^65535
    for i in range(0,len(blob),5):
        segment = i//5
        part = blob[i:i+5].ljust(5,b'\0')
        yield (0x2000+pipe*256+segment//256,(segment%256)*256+part[0],
               *struct.unpack('>HH',part[1:]))


def bits_for(groups):
    return [bit for a,b,c,d in groups for bit in group(b,c,d,a,upper=True)]


class Upper(unittest.TestCase):
    def setUp(self):
        self.decoder = radio.BroadcastDecoder(radio.RDSDecoder)

    def test_air(self):
        file = list(transfer(png()))
        x = composite(station(),16,ppm=19)
        for i,hz in enumerate((66500,71250,76000)):
            bits = bits_for(file[:2]+file[2+i::3])
            x += composite(bits,16,ppm=19,level=.027,carrier=hz,start=34*i)
        path = radio.ModulationPath()
        for block in x:
            state = radio.inspect(modulate(block),path=path,decoder=self.decoder)['_broadcast']
        self.assertEqual(state['info']['ps'],'CLASSIC')
        for s in state['upper']:
            self.assertTrue(s['sync'])
            self.assertGreater(s['blocks'],130)
            self.assertLess(s['errors'],4)
        image = state['files']['logo']['image']
        self.assertEqual(state['_images'][image['id']],('image/png',png()))
        self.assertTrue(image['crc'])
        for block in composite(station(),4):
            state = self.decoder.feed(block)
        self.assertFalse(any(s['sync'] for s in state['upper']))
        self.assertFalse(state['_images'])
        self.assertTrue(state['sync'])

    def test_noise_and_reset(self):
        for block in composite(station(),8):
            t = np.arange(len(block))/256000
            state = self.decoder.feed(block+.027*np.cos(2*np.pi*66500*t))
        self.assertFalse(any(s['sync'] for s in state['upper']))
        stream = self.decoder.upper[1]
        stream.bits_in(bits_for([(0x8000,0xff80,0,16)]*3),1)
        self.assertTrue(stream.sync)
        self.assertIn(0,self.decoder.pipes)
        self.decoder.reset()
        self.assertFalse(stream.sync)
        self.assertFalse(self.decoder.pipes)

    def test_crc_repeat(self):
        desc,check,*parts = transfer(png())
        first = (*parts[0][:3],0)
        for item in [desc,first,*reversed(parts[1:]),parts[1],check]:
            self.decoder.receive(*item,0)
        f = self.decoder.pipes[3]
        self.assertEqual(f.status,'Erro de CRC')
        self.assertFalse(self.decoder.images)
        for item in parts:
            self.decoder.receive(*item,0)
        self.assertEqual(self.decoder.images['logo'][1],png())
        self.assertEqual(f.count,len(png()))
        self.assertEqual(f.status,'Recebido')

    def test_slide(self):
        for item in transfer(png(),1,0xff80,False):
            self.decoder.receive(*item,0)
        self.assertFalse(self.decoder.latest['slide']['crc'])
        for item in transfer(b'<svg onload="bad"/>',1,0xff80):
            self.decoder.receive(*item,0)
        self.assertEqual(self.decoder.pipes[1].status,'Formato inválido')
        self.assertEqual(self.decoder.images['slide'][1],png())
        self.decoder.receive(0x8003,0xff7f,3,65535,0)
        self.assertNotIn(3,self.decoder.pipes)

    def test_jpeg_chunks(self):
        # JPEG de teste de 2 x 2 pixels, sem dependência de codecs no equipamento.
        jpg = base64.b64decode(
            b'/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHB'
            b'wgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIy'
            b'MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAACAAIDASIAAhEBAx'
            b'EB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAA'
            b'AAAAAAAAAAAABgf/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCbgK+Pv//Z')
        desc,_,*parts = transfer(jpg,2,0xff80)
        for item in [desc,*reversed(parts)]:
            self.decoder.receive(*item,0)
        self.assertEqual(self.decoder.pipes[2].status,'Aguardando CRC')
        self.assertFalse(self.decoder.images)
        for i in range(0,len(jpg),80):
            crc = binascii.crc_hqx(jpg[i:i+80],65535)^65535
            self.decoder.receive(desc[0],desc[1],0x1200+i//80,crc,0)
        self.assertEqual(self.decoder.images['slide'],('image/jpeg',jpg))

    def test_blocks(self):
        stream = self.decoder.upper[0]
        block = bits_for([(0x2010,0x8f00,0,1)])
        stream.bits_in(block,1)
        stream.bits_in(group(0x800,0,0,0),1)
        self.assertEqual(stream.snapshot(1)['groups'],dict(C=1,T=1))
        block[28] ^= 1
        stream.bits_in(block,2)
        self.assertEqual(stream.snapshot(2)['errors'],1)
        self.assertFalse(stream.snapshot(5)['sync'])
