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
    def __init__(self, aid, descriptor, size, now):
        self.key = aid,descriptor,size
        self.kind = _RFT_APPS[aid]
        self.size = size
        self.file_id = (descriptor>>2)&63
        self.version = (descriptor>>8)&7
        self.crc = bool(descriptor&0x800)
        self.last = self.started = self.progress = now
        self.finished = None
        self.toggle = None
        self.previous_index = -1
        self.since_wrap = 0
        self.cycles = 1
        self.last_missing = None
        self.repeated = self.recovered = self.crc_errors = 0
        self.data = bytearray(self.size)
        self.present = bytearray((self.size+4)//5)
        self.retry = bytearray(len(self.present))
        self.count = 0
        self.mode = None
        self.checks = {}
        self.bad_chunks = []
        self.status = 'Recebendo'

    def change(self, other):
        reasons = []
        for field,label in [('file_id','ID'),('version','versão'),('size','tamanho'),('crc','uso de CRC')]:
            old,new = getattr(self,field),getattr(other,field)
            if old!=new:
                reasons.append(f'{label} {old} → {new}' if field!='crc' else 'uso de CRC alterado')
        return ', '.join(reasons)

    def segment(self, a, b, c, d, now):
        index = ((a&127)<<8)|(b>>8)
        total = len(self.present)
        if index>=total:
            return False
        self.last = now
        toggle = (a>>7)&1
        start = index*5
        part = bytes([b&255,c>>8,c&255,d>>8,d&255])[:self.size-start]
        # Um slide sem CRC pode mudar de conteúdo a cada alternância.
        if self.toggle not in (None,toggle) and not self.crc and self.kind=='slide':
            return 'novo slide sem CRC'
        if self.present[index] and self.data[start:start+len(part)]!=part:
            return f'conteúdo divergente no segmento {index}'
        # Os três fluxos podem entregar o fim e o início fora de ordem.
        # As voltas estimadas afetam apenas os contadores, nunca a posição.
        if (self.previous_index>=total*.75 and index<total*.25 and self.finished is None
                and (self.cycles==1 or self.since_wrap>=total//2)):
            self.cycles += 1
            self.since_wrap = 0
            self.last_missing = self.present.count(0)
            self.retry[:] = self.present.translate(_RFT_MISSING)
        self.since_wrap += 1
        self.previous_index = index
        self.toggle = toggle
        if self.present[index]:
            self.repeated += 1
            return False
        self.recovered += self.retry[index]
        self.retry[index] = 0
        self.data[start:start+len(part)] = part
        self.present[index] = 1
        self.count += len(part)
        self.progress = now
        return True

    def checksum(self, c, d, now):
        mode,index = (c>>9)&7,c&511
        if not self.crc or mode==6:
            return False
        if mode==7:
            mode = 1+(self.size>40960)+(self.size>81920)
        step = 40<<mode if mode else self.size
        if index*step>=self.size:
            return False
        self.last = now
        if self.mode is not None and mode!=self.mode:
            return 'modo de CRC alterado'
        if index in self.checks:
            return False if self.checks[index]==d else f'CRC alterado no trecho {index}'
        self.mode,self.step = mode,step
        self.checks[index] = d
        self.progress = now
        return True

    def check(self):
        if self.count<self.size:
            return 'Recebendo'
        if self.crc:
            if self.mode is None or len(self.checks)*self.step<self.size:
                return 'Aguardando CRC'
            self.bad_chunks.clear()
            for i,expected in self.checks.items():
                start = i*self.step
                end = min(start+self.step,self.size)
                if binascii.crc_hqx(self.data[start:end],65535)^65535!=expected:
                    self.crc_errors += 1
                    self.bad_chunks.append(i)
                    for j in range(start//5,(end+4)//5):
                        self.present[j] = 0
                        self.retry[j] = 1
                    self.count -= end-start
            if self.count!=self.size:
                return 'Erro de CRC'
        return 'Recebido' if _rft_image(self.data) else 'Formato inválido'

    def snapshot(self, pipe, now, image):
        elapsed = max(0,(now if self.finished is None else self.finished)-self.started)
        total = len(self.present)
        pending = total-(self.count+4)//5
        holes = []
        at = 0
        for _ in range(min(6,pending)):
            at = self.present.index(0,at)
            holes.append(at)
            at += 1
        crc = 'Não anunciado'
        if self.crc:
            if self.status in ('Recebido','Formato inválido'):
                crc = 'OK'
            elif self.bad_chunks:
                crc = 'Erro'
            elif self.mode is None:
                crc = 'Aguardando'
            else:
                crc = 'Pendente'
        return dict(size=self.size,received=self.count,status=self.status,image=image,
                    pipe=pipe,fileId=self.file_id,version=self.version,cycles=self.cycles,
                    segments=total,missing=pending,holes=holes,previousMissing=self.last_missing,
                    repeated=self.repeated,recovered=self.recovered,
                    seconds=round(elapsed,1),speed=round(self.count/elapsed,1) if elapsed>0 else None,
                    idle=round(max(0,now-self.progress),1) if self.finished is None else 0,
                    crc=crc,crcErrors=self.crc_errors,checks=len(self.checks),
                    badChunks=sorted(self.bad_chunks)[:6],
                    expected=(self.size+self.step-1)//self.step if self.mode is not None else None)


_RFT_MISSING = bytes.maketrans(bytes([0,1]),bytes([1,0]))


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
        self.completed = []
        self.pipes = {}
        self.latest = {}
        self.images = {}

    def event(self, message):
        self.events.appendleft((int(time.time()),message))

    def receive(self, a,b,c,d,now):
        if a&0xfff0==0x8000:
            pipe = a&15
            file = self.pipes.get(pipe)
            if file and file.key[0]!=b:
                self.event(f'Canal RFT {pipe} · aplicação alterada')
                del self.pipes[pipe]
                file = None
            if b not in _RFT_APPS:
                return
            if c>>12==0:
                size = ((c&3)<<16)|d
                if not 0<size<=163840:
                    if self.pipes.pop(pipe,None):
                        self.event(f'Canal RFT {pipe} · tamanho inválido')
                    return
                if not file or file.key!=(b,c,size):
                    new = self.pipes[pipe] = _RFTFile(b,c,size,now)
                    reason = 'reinício por '+file.change(new) if file else 'transferência iniciada'
                    self.event(f'{_RFT_NAMES[new.kind]} · RFT {pipe} · {reason}')
                else:
                    file.last = now
                return
            if c>>12!=1 or not file:
                return
            changed = file.checksum(c,d,now)
        elif a>>12==2:
            pipe = (a>>8)&15
            file = self.pipes.get(pipe)
            if not file:
                return
            changed = file.segment(a,b,c,d,now)
        else:
            return
        if not changed:
            return
        if isinstance(changed,str):
            self.event(f'{_RFT_NAMES[file.kind]} · RFT {pipe} · reinício por {changed}')
            file = self.pipes[pipe] = _RFTFile(*file.key,now)
            if a>>12==2:
                file.segment(a,b,c,d,now)
            else:
                file.checksum(c,d,now)
        status = file.check()
        if file.status==status:
            return
        file.status = status
        if status in ('Formato inválido','Recebido'):
            file.finished = now
        if status=='Recebido':
            raw = bytes(file.data)
            mime,w,h = _rft_image(raw)
            key = hashlib.sha256(raw).hexdigest()
            self.images[file.kind] = (mime,raw)
            self.latest[file.kind] = dict(id=key,width=w,height=h,format=mime[6:].upper(),crc=file.crc)
            # Guardar o diagnóstico antes que outro grupo altere o canal RFT.
            receipt = file.snapshot(pipe,now,None)
            receipt.pop('image')
            receipt.update({k:v for k,v in self.latest[file.kind].items() if k!='crc'})
            receipt.update(kind=file.kind,at=int(time.time()),pi=self.pi)
            self.completed.append((receipt,mime,raw))
            status = 'recebido com CRC' if file.crc else 'recebido sem CRC de arquivo'
            if file.recovered:
                status += f' · recuperados {file.recovered}'
        if status not in ('Aguardando CRC','Recebendo'):
            self.event(_RFT_NAMES[file.kind]+' · '+status)

    def feed(self, mpx):
        base = self.classic.feed(mpx)
        pi = base['info'].get('pi')
        if pi and self.pi and pi!=self.pi:
            self.clear_files()
            self.events.clear()
            self.event(f'Nova identificação PI · {self.pi:04X} → {pi:04X}')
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
        if not any(locks) and self.pipes:
            self.event('Recepção reiniciada · perda dos três sincronismos')
            self.clear_files()
        files = {}
        now = time.monotonic()
        for pipe,f in list(self.pipes.items()):
            if now-f.last>120:
                del self.pipes[pipe]
                self.event(f'{_RFT_NAMES[f.kind]} · RFT {pipe} · 120 s sem atividade')
                continue
            files[f.kind] = f.snapshot(pipe,now,self.latest.get(f.kind))
        for k in set(self.images)-set(files):
            del self.images[k],self.latest[k]
        if self.completed:
            base['_completed'],self.completed = self.completed,[]
        base.update(upper=streams,events=list(self.events),files=files,
                    _images={self.latest[k]['id']:v for k,v in self.images.items() if k in files})
        return base
