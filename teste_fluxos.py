"""Bancada de quatro fluxos sintéticos em tempo real. Executar como script no Linux."""
import tempfile,json,time,os
from pathlib import Path
import radio, monitor
import threading
with tempfile.TemporaryDirectory() as folder:
    d=Path(folder)
    for i, mode in enumerate(['silence','normal','normal','normal']):
        (d/str(i)).write_bytes(radio.synthetic(mode))
    fake=d/'rtl_sdr'
    fake.write_text("""#!/usr/bin/env python3
import sys,os,time,pathlib
f=pathlib.Path(__file__).parent/sys.argv[2]
b=f.read_bytes()
try:
    for i in range(60):
        sys.stdout.buffer.write(b)
        sys.stdout.buffer.flush()
        time.sleep(.25)
except BrokenPipeError:
    pass
""")
    fake.chmod(0o700)
    radio.command = lambda preset: [str(fake), '-d', str(int(preset['port'][-1])-1)]
    sent=[]
    rows=json.loads(Path('presets.json').read_text())
    for index, row in enumerate(rows,1):
        row.update(enabled=True,port=f'123456789abc:{index}')
    m=monitor.Monitor(rows,sent.append)
    counts=[0]*4
    def run(c):
        listener=c.audio.subscribe(sync=True)
        c.audio.request_stereo(0)
        g=radio.stream(c.p,c.audio,c.acquisition)
        try:
            for i in range(41):
                v=next(g)
                with m.lock:
                    c.update(v)
                if i%4==0:
                    grid=m.multichannel_view()
                    assert len(grid['channels'])==4
                    assert len(grid['channels'][c.slot-1]['spectrum'])==401
                    assert len(json.dumps(grid,allow_nan=False))<15000
                packet=listener.get(timeout=2)
                assert c.audio.request_stereo(i)["rows"][-1]["locked"]
                assert len(packet)==32188
                header=radio.FRAME.unpack_from(packet)
                assert header[:3]==(b'FM41',1023,i+1), header[:3]
                counts[c.slot-1]+=1
        finally:
            c.audio.unsubscribe(listener)
            g.close()
    threads=[threading.Thread(target=run,args=(c,)) for c in m.channels]
    for t in threads:t.start()
    for t in threads:t.join()
    assert counts==[41]*4, counts
    for channel in m.channels:
        assert len(channel.mod.cascade)==41
        last=channel.mod.cascade[-2][0]
        update=channel.mod.waterfall(last)
        assert len(update['lines'])==1 and len(json.dumps(update))<4500
        assert len(channel.mod.series)==41 and channel.mod.current['total']>0
        assert channel.mod.analysis(time.monotonic())['seconds'] > 10
        health = channel.acquisition.snapshot()
        assert health['blocks']==41 and health['gaps']==0 and health['cpu'] is not None, health
    print('Escuta simultânea OK · 41 blocos por canal')
    print(sent, m.command('/status'))
    assert len(sent)==1 and 'silêncio' in sent[0] and 'Classic Pan' in sent[0]
    assert m.channels[1].m['rf']>-20
