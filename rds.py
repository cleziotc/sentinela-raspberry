"""RDS clássico. Um decodificador por sintonia, antes da deênfase e da escuta."""
from collections import Counter, deque
from datetime import datetime, timedelta
import time

import numpy as np
from scipy import signal


# IEC 62106. MPX a 256 kHz, blocos de 250 ms. A fase de 57 kHz se repete
# exatamente a cada bloco. A temporização dos bits, por outro lado, não.
_RDS_LO = {hz:np.exp((-2j*np.pi*hz/256000)*np.arange(64000)).astype('complex64')
           for hz in (57000,66500,71250,76000)}
_RDS_LP = signal.firwin(161,4100,fs=256000).astype('f')
# Rejeitar as portadoras vizinhas antes de reduzir para 16 kHz.
_RDS_UPPER_LP = signal.firwin(321,2375,fs=256000,window=('kaiser',9)).astype('f')
_RDS_INTERP = signal.firwin(381,1/19).astype('f')
# Filtro casado com os dois pulsos opostos separados por meio bit.
_rds_f = np.fft.fftfreq(512,1/16)
_rds_h = np.where(abs(_rds_f)<2,1j*np.sin(np.pi*_rds_f/2)*np.cos(np.pi*_rds_f/4),0)
_RDS_MATCH = np.fft.fftshift(np.fft.ifft(_rds_h).real)[216:297].astype('f')
_RDS_CLOCK = np.exp(2j*np.pi*np.arange(16)/16).astype('complex64')


def _rds_crc(word):
    for bit in range(25,9,-1):
        if word & (1<<bit):
            word ^= 0x5b9 << (bit-10)
    return word


_RDS_HI = tuple(_rds_crc(i<<18) for i in range(256))
_RDS_LOBYTE = tuple(_rds_crc(i<<10) for i in range(256))
_RDS_OFFSETS = (0xfc,0x198,0x168,0x1b4)
_RDS_CHARS = (' '*32+''.join(chr(i) for i in range(32,127))+' '+
              'áàéèíìóòúùÑÇŞß¡Ĳâäêëîïôöûüñçşğıĳ'
              'ªα©‰Ğěňőπ€£$←↑→↓º¹²³±İńűμ¿÷°¼½¾§'
              'ÁÀÉÈÍÌÓÒÚÙŘČŠŽĐĿÂÄÊËÎÏÔÖÛÜřčšžđŀ'
              'ÃÅÆŒŷÝÕØÞŊŔĆŚŹŦðãåæœŵýõøþŋŕćśźŧ ').replace('$','`',1)


def _rds_text(data):
    return ''.join(_RDS_CHARS[i] for i in data).rstrip()


class RDSDecoder:
    """Recuperação diferencial, enquadramento e montagem apenas de grupos válidos."""
    def __init__(self, carrier=57000, handler=None):
        self.carrier = carrier
        self.handler = handler
        self.reset()

    def reset(self):
        self.clock = None
        self.sign = 1
        self.last_sample = None
        self.tail = np.empty(0,'complex64')
        self.bits = 0
        self.pending = 0
        self.sync = False
        self.bad = 0
        self.frame = []
        self.quality = deque(maxlen=3000)
        self.groups = deque(maxlen=800)
        self.history = deque(maxlen=40)
        self._service(None)

    def _service(self, pi):
        self.info = {} if pi is None else {'pi':pi}
        self.seen = {}
        self.parts = {}
        self.af = []
        self.af_count = 0
        self.rtplus = None
        self.partial_at = {}

    def feed(self, mpx):
        # A demodulação corta as bordas do FIR de RF. Repor o intervalo
        # ausente preserva os 296,875 símbolos por bloco sem repetir dados.
        if not 63900<=len(mpx)<=64000:
            raise ValueError('Tamanho de MPX incorreto')
        base = np.zeros(64000,'complex64')
        base[:len(mpx)] = mpx*_RDS_LO[self.carrier][:len(mpx)]
        # A portadora de 71,25 kHz avança meia volta a cada 250 ms.
        if self.carrier==71250:
            if self.sign<0:
                base *= -1
            self.sign *= -1
        if self.handler:
            low = signal.upfirdn(_RDS_UPPER_LP,base,down=16)[10:4010]
        else:
            low = signal.upfirdn(_RDS_LP,base,down=16)[5:4005]
        wave = signal.resample_poly(low,19,16,window=_RDS_INTERP)
        matched = np.convolve(wave,_RDS_MATCH,'same')
        # Não sincronizar com cópias residuais de outro fluxo nos lóbulos
        # do filtro, mesmo se os blocos daquela cópia tiverem CRC correto.
        if self.handler and abs(matched[50:-50]).mean()<.00015:
            self.sync = False
            self.frame = []
            self.pending = self.bad = self.bits = 0
            self.clock = self.last_sample = None
            self.tail = np.empty(0,'complex64')
            return self.snapshot(time.monotonic())
        # O primeiro harmônico da potência do filtro localiza o centro do bit.
        energy = (abs(matched[7:-7])**2).reshape(-1,16).sum(axis=0)
        phase = (7+np.angle(energy@_RDS_CLOCK)*8/np.pi)%16
        if self.clock is None:
            self.clock = phase
        else:
            self.clock += .8*((phase-self.clock+8)%16-8)
        # Conservar uma borda para decidir o próximo bit sem omitir ou
        # duplicar símbolos quando a fase atravessa o limite da janela.
        data = np.concatenate((self.tail,matched))
        indices = np.arange(round(self.clock)+len(self.tail),len(data)-8,16)
        self.clock += len(indices)*16-len(matched)
        self.tail = matched[-16:]
        samples = data[indices]
        prior = samples[0] if self.last_sample is None else self.last_sample
        symbols = (samples*np.conj(np.r_[prior,samples[:-1]])).real<0
        self.last_sample = samples[-1]
        self.bits_in(symbols.tolist(),time.monotonic())
        return self.snapshot(time.monotonic())

    def _count_blocks(self, now, count, errors):
        # O bloco de MPX tem uma única marca de tempo. Totalizar aqui evita
        # percorrer milhares de blocos por fluxo em cada atualização.
        if not self.quality or self.quality[-1][0]!=now:
            self.quality.append([now,0,0])
        self.quality[-1][1] += count
        self.quality[-1][2] += errors

    def bits_in(self, bits, now):
        for bit in bits:
            self.bits = ((self.bits<<1)|int(bit))&0x3ffffff
            if self.pending:
                self.pending -= 1
                continue
            word = self.bits>>10
            syndrome = _RDS_HI[word>>8]^_RDS_LOBYTE[word&255]^(self.bits&1023)
            index = len(self.frame)
            if not self.sync and not index and syndrome!=0xfc:
                continue
            expected = _RDS_OFFSETS[index]
            if index==2 and (not self.handler or self.frame[0]==0) and self.frame[1] is not None and self.frame[1]&0x800:
                expected = 0x350
            ok = syndrome==expected or (index==2 and self.frame[1] is None and syndrome==0x350)
            if self.sync:
                self._count_blocks(now,1,int(not ok))
                self.bad = 0 if ok else self.bad+1
                if self.bad>=5:
                    self.sync = False
                    self.frame = []
                    self._service(None)
                    self.bad = 0
                    continue
            elif not ok:
                self.frame = []
                continue
            self.pending = 25
            self.frame.append(word if ok else None)
            if len(self.frame)==4:
                a,b,c,d = self.frame
                self.frame = []
                if None in (a,b,c,d) or (not self.handler and (not a or (b&0x800 and c!=a))):
                    continue
                if not self.sync:
                    self.sync = True
                    self._count_blocks(now,4,0)
                if self.handler:
                    self.groups.append((now,'C' if a else 'T'))
                    self.handler(a,b,c,d,now)
                else:
                    self.group(a,b,c,d,now)

    def _write(self, key, value, now):
        if key in ('ps','rt') and value and value!=self.info.get(key):
            self.history.appendleft((int(time.time()),self.info['pi'],key,value))
        self.info[key] = value
        self.seen[key] = now

    def _segment(self,key,index,payload,count,now):
        # Não preencher lacunas com pedaços de uma mensagem anterior.
        parts = self.parts.setdefault(key,{})
        if (now-self.partial_at.get(key,now)>5 or
                (key=='ps' and index==0) or
                (index in parts and parts[index]!=payload)):
            parts.clear()
        self.partial_at[key] = now
        if key=='ps' and parts.get(index)==payload:
            return
        if key=='ps' and index!=len(parts):
            parts.clear()
            return
        parts[index] = payload
        if key=='rt':
            self.info['segments'] = len(parts)
        chunk = b''
        for n in range(count):
            if n not in parts:
                return
            chunk += parts[n]
            if key in ('rt','lps') and b'\r' in chunk:
                chunk = chunk.split(b'\r')[0]
                break
        if key=='lps':
            value = chunk.split(b'\0')[0].decode('utf8','replace').rstrip()
            value = ''.join(ch for ch in value if ch.isprintable())
        else:
            value = _rds_text(chunk)
        if key=='rt' and value!=self.info.get(key):
            self.info.pop('artist',None)
            self.info.pop('title',None)
        self._write(key,value,now)
        parts.clear()

    def group(self, pi, b, c, d, now):
        if self.info.get('pi')!=pi:
            self._service(pi)
        typ = b>>11
        group = str(typ>>1)+'AB'[typ&1]
        self.groups.append((now,group))
        info = self.info
        info.update(pty=(b>>5)&31,tp=bool(b&1024),last=group)
        cd = (c<<16|d).to_bytes(4,'big')
        if typ in (0,1):
            self._write('ta',bool(b&16),now)
            self._write('music',bool(b&8),now)
            self._segment('ps',b&3,cd[2:],4,now)
            if typ==0:
                for code in cd[:2]:
                    if 224<=code<=249:
                        self.af_count = code-224
                        self.af = []
                        if not self.af_count:
                            self._write('af',[],now)
                    elif 1<=code<=204 and self.af_count:
                        self.af.append(round(87.5+code/10,1))
                        if len(self.af)==self.af_count:
                            self._write('af',sorted(set(self.af)),now)
                            self.af_count = 0
        elif typ==2 and c>>12==0:
            self._write('ecc',f'{c&255:02X}',now)
        elif typ in (4,5):
            flag = 'AB'[(b>>4)&1]
            if (group,flag)!=(info.get('format'),info.get('flag')):
                self.parts.pop('rt',None)
                for field in ('rt','artist','title'):
                    info.pop(field,None)
                info.update(format=group,flag=flag)
            self._segment('rt',b&15,cd if typ==4 else cd[2:],16,now)
        elif typ==6:
            if d==0x4bd7 and b&31 in (10,12,14,16,18,22,24,26):
                self.rtplus = b&31
            elif self.rtplus==b&31:
                self.rtplus = None
                info.pop('artist',None)
                info.pop('title',None)
        elif typ==8:
            mjd = ((b&3)<<15)|(c>>1)
            h,m = ((c&1)<<4)|(d>>12),(d>>6)&63
            offset = (d&31)*(-30 if d&32 else 30)
            if mjd and h<24 and m<60 and abs(offset)<=840:
                local = datetime(1858,11,17)+timedelta(days=mjd,hours=h,minutes=m+offset)
                zone = ('−' if offset<0 else '+')+f'{abs(offset)//60:02d}:{abs(offset)%60:02d}'
                self._write('ct',local.strftime('%d/%m/%Y %H:%M')+' UTC'+zone,now)
        elif typ==20:
            if info.get('ptyn_flag')!=b&16:
                info['ptyn_flag'] = b&16
                self.parts.pop('ptyn',None)
            self._segment('ptyn',b&1,cd,2,now)
        elif typ==30:
            self._segment('lps',b&7,cd,8,now)
        elif typ==self.rtplus and info.get('rt'):
            if not b&8:
                info.pop('artist',None)
                info.pop('title',None)
                return
            for tag,start,size in [(((b&7)<<3)|(c>>13),(c>>7)&63,(c>>1)&63),
                                   (((c&1)<<5)|(d>>11),(d>>5)&63,d&31)]:
                if tag in (1,4) and start+size<len(info['rt']):
                    self._write('title' if tag==1 else 'artist',info['rt'][start:start+size+1],now)

    def snapshot(self, now):
        for buf in (self.quality,self.groups):
            while buf and now-buf[0][0]>=60:
                buf.popleft()
        if self.sync and (not self.groups or now-self.groups[-1][0]>2):
            self.sync = False
            self.frame = []
            self.pending = self.bad = 0
            self._service(None)
        for key,age in [('ta',15),('music',15),('ps',15),('rt',60),('artist',60),('title',60),('ct',130),
                        ('ecc',90),('af',60),('ptyn',60),('lps',60)]:
            if now-self.seen.get(key,now)>age:
                self.info.pop(key,None)
                self.parts.pop(key,None)
                self.seen.pop(key,None)
        if now-self.partial_at.get('rt',now)>60:
            self.info.pop('segments',None)
            self.info.pop('flag',None)
            self.info.pop('format',None)
            self.parts.pop('rt',None)
        info = dict(self.info) if self.sync else {}
        if 'rt' not in info:
            info.pop('artist',None)
            info.pop('title',None)
        counts,errors = [0]*12,[0]*12
        for at,n,bad in self.quality:
            i = 11-min(11,max(0,int((now-at)/5)))
            counts[i] += n
            errors[i] += bad
        return dict(info=info,sync=self.sync,blocks=sum(counts),
                    errors=sum(errors),trend=[round(100*(1-e/n),1) if n else None
                                              for n,e in zip(counts,errors)],
                    groups=dict(Counter(g for _,g in self.groups)),history=list(self.history),
                    age=round(now-self.groups[-1][0],2) if self.groups and self.sync else None)
