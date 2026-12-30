"""Bancada RDS2 com quatro fluxos simultâneos, sem receptores externos."""
import base64
import binascii
import struct
import unittest
import zlib

from test_rds import composite, group, modulate, np, radio, station


def png(red=0):
    def chunk(name,data):
        return struct.pack('>I',len(data))+name+data+struct.pack('>I',binascii.crc32(name+data))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,2,0,0,0))
            +chunk(b'IDAT',zlib.compress(bytes([0,red,255,221])))+chunk(b'IEND',b''))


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


def sample_jpeg():
    # JPEG de teste de 2 x 2 pixels, sem dependência de codecs no equipamento.
    return base64.b64decode(
        b'/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHB'
        b'wgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIy'
        b'MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAACAAIDASIAAhEBAx'
        b'EB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAf/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAA'
        b'AAAAAAAAAAAABgf/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCbgK+Pv//Z')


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
        receipts = []
        for block in x:
            state = radio.inspect(modulate(block),path=path,decoder=self.decoder)['_broadcast']
            receipts.extend(state.get('_completed',()))
        self.assertTrue(receipts)
        self.assertTrue(all(raw==png() and info['crc']=='OK' for info,_,raw in receipts))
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
        self.assertEqual(f.snapshot(3,2,None)['badChunks'],[0])
        self.assertFalse(self.decoder.images)
        for item in parts:
            self.decoder.receive(*item,0)
        self.assertEqual(self.decoder.images['logo'][1],png())
        self.assertEqual(f.count,len(png()))
        self.assertEqual(f.status,'Recebido')
        stats=f.snapshot(3,12,None)
        self.assertEqual(stats['badChunks'],[])
        self.assertEqual(stats['crcErrors'],1)
        self.assertEqual(stats['recovered'],len(parts))
        self.assertEqual(stats['cycles'],1)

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
        jpg = sample_jpeg()
        desc,_,*parts = transfer(jpg,2,0xff80)
        for item in [desc,*reversed(parts)]:
            self.decoder.receive(*item,0)
        self.assertEqual(self.decoder.pipes[2].status,'Aguardando CRC')
        self.assertFalse(self.decoder.images)
        for i in range(0,len(jpg),80):
            crc = binascii.crc_hqx(jpg[i:i+80],65535)^65535
            self.decoder.receive(desc[0],desc[1],0x1200+i//80,crc,0)
        self.assertEqual(self.decoder.images['slide'],('image/jpeg',jpg))

    def test_station_logo_13294(self):
        # Arquivo com o mesmo comprimento e último segmento do ensaio em campo.
        jpg = sample_jpeg()
        delta = 13294-len(jpg)
        raw = jpg[:2]+b'\xff\xfe'+struct.pack('>H',delta-2)+bytes(delta-4)+jpg[2:]
        for crc in (False,True):
            for missing in (0,185,2658):
                with self.subTest(crc=crc,missing=missing):
                    self.decoder.reset()
                    rows = list(transfer(raw,pipe=4,crc=crc))
                    a,b,c,d = rows[0]
                    rows[0] = (a,b,c|(6<<2),d)
                    prefix = 1+int(crc)
                    for i,row in enumerate(rows):
                        if i!=missing+prefix:
                            self.decoder.receive(*row,i/34)
                    file = self.decoder.pipes[4]
                    stats = file.snapshot(4,80,None)
                    self.assertEqual(stats['missing'],1)
                    self.assertEqual(stats['holes'],[missing])
                    self.assertEqual(stats['received'],13290 if missing==2658 else 13289)
                    self.assertEqual(stats['segments'],2659)
                    self.assertEqual(stats['fileId'],6)
                    self.assertEqual(stats['version'],0)
                    self.assertFalse(self.decoder.images)
                    self.assertFalse(self.decoder.completed)
                    for row in rows[:prefix]:
                        self.decoder.receive(*row,81)
                    for i,row in enumerate(rows[prefix:]):
                        self.decoder.receive(row[0]^128,*row[1:],82+i/34)
                        if i==missing:
                            break
                    self.assertEqual(self.decoder.images['logo'],('image/jpeg',raw))
                    [(receipt,mime,blob)] = self.decoder.completed
                    self.assertEqual((mime,blob),('image/jpeg',raw))
                    stats = file.snapshot(4,200,None)
                    for key in ('size','fileId','version','cycles','recovered','repeated','crc','seconds','speed'):
                        self.assertEqual(receipt[key],stats[key])
                    self.assertEqual(stats['status'],'Recebido')
                    self.assertEqual(stats['received'],13294)
                    self.assertEqual(stats['recovered'],1)
                    self.assertEqual(stats['previousMissing'],1)
                    self.assertEqual(stats['repeated'],missing)
                    self.assertEqual(stats['cycles'],2)
                    self.assertEqual(stats['crc'],'OK' if crc else 'Não anunciado')
                    self.assertAlmostEqual(stats['seconds'],82+missing/34,delta=.06)
                    self.assertAlmostEqual(stats['speed'],13294/(82+missing/34),delta=.06)

    def test_divergent_repeat_and_new_version(self):
        desc,first,second,*_ = transfer(png(),crc=False)
        for row in (desc,first,second,first):
            self.decoder.receive(*row,1)
        file = self.decoder.pipes[3]
        self.assertEqual(file.repeated,1)
        self.decoder.receive(first[0]^128,*first[1:3],first[3]^1,2)
        self.assertEqual(self.decoder.pipes[3].count,5)
        self.assertIn('divergente',self.decoder.events[0][1])
        self.decoder.receive(desc[0],desc[1],desc[2]+256,desc[3],3)
        self.assertEqual(self.decoder.pipes[3].count,0)
        self.assertIn('versão 0 → 1',self.decoder.events[0][1])
        self.decoder.receive(desc[0],desc[1],desc[2]+260,desc[3],4)
        self.assertIn('ID 0 → 1',self.decoder.events[0][1])

    def test_crc_stats_and_retry(self):
        desc,check,*parts = transfer(png())
        for row in [desc,*parts]:
            self.decoder.receive(*row,0)
        file = self.decoder.pipes[3]
        self.assertEqual(file.snapshot(3,4,None)['crc'],'Aguardando')
        self.decoder.receive(*check,5)
        self.assertEqual(file.snapshot(3,7,None)['crc'],'OK')
        self.decoder.receive(*check[:3],check[3]^1,8)
        self.assertIn('CRC alterado',self.decoder.events[0][1])
        self.assertEqual(self.decoder.pipes[3].count,0)

    def test_new_slide(self):
        desc,first,second,*_ = transfer(png(),aid=0xff80,crc=False)
        for row in (desc,first,second):
            self.decoder.receive(*row,1)
        self.decoder.receive(first[0]^128,*first[1:],2)
        self.assertEqual(self.decoder.pipes[3].count,5)
        self.assertIn('novo slide',self.decoder.events[0][1])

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
