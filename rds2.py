"""Fluxos adicionais do MPX e recepção em memória de imagens via RFT."""
import binascii
from collections import deque
import hashlib
import time


_RFT_APPS = {0xff7f:'logo', 0xff80:'slide'}
_RFT_NAMES = {'logo':'Logotipo', 'slide':'Imagem'}


def _rft_image(raw):
    """Aceitar somente imagens raster delimitadas, com dimensões limitadas."""
    def number(b):
        return int.from_bytes(b,'big')

    if raw.startswith(b'\x89PNG\r\n\x1a\n') and raw[8:16]==b'\0\0\0\rIHDR':
        width,height = number(raw[16:20]),number(raw[20:24])
        pos,content = 8,False
        while pos+12<=len(raw):
            end = pos+8+number(raw[pos:pos+4])
            if end+4>len(raw) or binascii.crc32(raw[pos+4:end])!=number(raw[end:end+4]):
                return
            kind = raw[pos+4:pos+8]
            if kind==b'acTL':
                return
            content |= kind==b'IDAT' and end>pos+8
            if kind==b'IEND':
                if not content or end+4!=len(raw) or end!=pos+8:
                    return
                break
            pos = end+4
        else:
            return
        mime = 'image/png'
    elif raw.startswith(b'\xff\xd8') and raw.endswith(b'\xff\xd9'):
        pos = 2
        width = height = 0
        while pos+4<len(raw) and raw[pos]==255:
            marker = raw[pos+1]
            if marker==255:
                pos += 1
                continue
            size = number(raw[pos+2:pos+4])
            if size<2 or pos+2+size>len(raw)-2:
                return
            if marker in (192,193,194) and size>=8:
                height,width = number(raw[pos+5:pos+7]),number(raw[pos+7:pos+9])
            if marker==218:
                break
            pos += 2+size
        else:
            return
        mime = 'image/jpeg'
    else:
        return
    if 0<width<=2048 and 0<height<=2048:
        return mime,width,height


class _RFTFile:
    def __init__(self, aid, descriptor, size):
        self.key = aid,descriptor,size
        self.kind = _RFT_APPS[aid]
        self.size = size
        self.crc = bool(descriptor&0x800)
        self.last = None
        self.toggle = None
        self.clear()

    def clear(self):
        self.data = bytearray(self.size)
        self.present = bytearray((self.size+4)//5)
        self.count = 0
        self.mode = None
        self.checks = {}
        self.status = 'Recebendo'

    def segment(self, a, b, c, d):
        index = ((a&127)<<8)|(b>>8)
        if index>=len(self.present):
            return False
        toggle = (a>>7)&1
        if self.toggle is not None and self.toggle!=toggle and not self.crc:
            self.clear()
        self.toggle = toggle
        if self.present[index]:
            return False
        start = index*5
        part = bytes([b&255,c>>8,c&255,d>>8,d&255])[:self.size-start]
        self.data[start:start+len(part)] = part
        self.present[index] = 1
        self.count += len(part)
        return True

    def checksum(self, c, d):
        mode,index = (c>>9)&7,c&511
        if not self.crc or mode==6 or self.status=='Recebido':
            return False
        if mode==7:
            mode = 1+(self.size>40960)+(self.size>81920)
        step = 40<<mode if mode else self.size
        if index*step>=self.size:
            return False
        if mode!=self.mode:
            self.mode,self.step,self.checks = mode,step,{}
        self.checks[index] = d
        return True

    def check(self):
        if self.count<self.size:
            return 'Recebendo'
        if self.crc:
            if self.mode is None or len(self.checks)*self.step<self.size:
                return 'Aguardando CRC'
            for i,expected in self.checks.items():
                start = i*self.step
                end = min(start+self.step,self.size)
                if binascii.crc_hqx(self.data[start:end],65535)^65535!=expected:
                    # Recolher os segmentos ruins na próxima repetição.
                    for j in range(start//5,(end+4)//5):
                        self.present[j] = 0
                    self.count -= end-start
            if self.count!=self.size:
                return 'Erro de CRC'
        return 'Recebido' if _rft_image(self.data) else 'Formato inválido'


class BroadcastDecoder:
    """Cada fluxo tem relógio e sincronismo próprios. Os canais RFT são compartilhados."""
    def __init__(self, decoder):
        self.classic = decoder()
        self.upper = [decoder(hz,self.receive) for hz in (66500,71250,76000)]
        self.reset()

    def reset(self):
        self.classic.reset()
        self.pi = None
        self.events = deque(maxlen=16)
        self.locks = [False]*3
        for stream in self.upper:
            stream.reset()
        self.clear_files()

    def clear_files(self):
        self.pipes = {}
        self.latest = {}
        self.images = {}

    def event(self, message):
        self.events.appendleft((int(time.time()),message))

    def receive(self, a,b,c,d,now):
        if a&0xfff0==0x8000:
            pipe = a&15
            file = self.pipes.get(pipe)
            if b not in _RFT_APPS or (file and file.key[0]!=b):
                self.pipes.pop(pipe,None)
                file = None
            if b not in _RFT_APPS:
                return
            if c>>12==0:
                size = ((c&3)<<16)|d
                if not 0<size<=163840:
                    self.pipes.pop(pipe,None)
                    return
                if not file or file.key!=(b,c,size):
                    file = self.pipes[pipe] = _RFTFile(b,c,size)
                    self.event(_RFT_NAMES[file.kind]+' · transferência iniciada')
                file.last = now
                return
            if c>>12!=1 or not file or not file.checksum(c,d):
                return
        elif a>>12==2:
            file = self.pipes.get((a>>8)&15)
            if not file or not file.segment(a,b,c,d):
                return
        else:
            return
        file.last = now
        status = file.check()
        if file.status==status:
            return
        file.status = status
        if status=='Recebido':
            raw = bytes(file.data)
            mime,w,h = _rft_image(raw)
            key = hashlib.sha256(raw).hexdigest()
            if self.latest.get(file.kind,{}).get('id')==key:
                return
            self.images[file.kind] = (mime,raw)
            self.latest[file.kind] = dict(id=key,width=w,height=h,format=mime[6:].upper(),crc=file.crc)
            status = 'recebido com CRC' if file.crc else 'recebido sem CRC de arquivo'
        if status not in ('Aguardando CRC','Recebendo'):
            self.event(_RFT_NAMES[file.kind]+' · '+status)

    def feed(self, mpx):
        base = self.classic.feed(mpx)
        pi = base['info'].get('pi')
        if pi and self.pi and pi!=self.pi:
            self.clear_files()
            self.events.clear()
            self.locks = [False]*3
            for stream in self.upper:
                stream.reset()
        if pi:
            self.pi = pi
        streams = [stream.feed(mpx) for stream in self.upper]
        locks = [s['sync'] for s in streams]
        for i,lock in enumerate(locks):
            if self.locks[i]!=lock:
                self.event(f'Fluxo {i+1} · '+('sincronizado' if lock else 'perda de sincronismo'))
        self.locks = locks
        if not any(locks):
            self.clear_files()
        files = {}
        now = time.monotonic()
        for pipe,f in list(self.pipes.items()):
            if now-f.last>120:
                del self.pipes[pipe]
                self.event(_RFT_NAMES[f.kind]+' · transmissão inativa')
                continue
            files[f.kind] = dict(size=f.size,received=f.count,status=f.status,
                                 image=self.latest.get(f.kind))
        for k in set(self.images)-set(files):
            del self.images[k],self.latest[k]
        base.update(upper=streams,events=list(self.events),files=files,
                    _images={self.latest[k]['id']:v for k,v in self.images.items() if k in files})
        return base
