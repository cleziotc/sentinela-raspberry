"""Escuta HTTP e Web Audio no Chrome, com sinal FM gerado em memória."""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import unittest
from urllib.parse import unquote

import monitor
import radio


# Executado só no servidor temporário local. Exercita cookie, sessão e botões reais.
START = b"""<script>
fetch('/login',{method:'POST',headers:{'X-FM-Panel':'1','Content-Type':'application/json'},
 body:JSON.stringify({name:'fm',password:'teste'})}).then(r=>{if(r.ok)location.replace('/')})
</script>"""

PROBE = b"""<script>
(()=>{
 let clicked=false,analyser,finished=false,first
 function report(message){
  if(finished)return
  finished=true
  fetch('/probe?'+encodeURIComponent(message)).then(()=>{
   if(message==='OK'&&location.pathname==='/')location.replace('/modulacao')
   else if(message==='OK'&&!location.hash)location.replace('/modulacao?test=1#multicanal')
   else if(message==='OK'&&location.hash==='#multicanal')location.replace('/modulacao?test=2#cascata-1')
   else if(message==='OK'&&location.hash==='#cascata-1')location.replace('/modulacao?test=3#estereo-1')
   else if(message==='OK'&&location.hash==='#estereo-1')location.replace('/modulacao?test=4#rds-1')
  })
 }
 window.addEventListener('error',e=>report(e.message))
 setTimeout(()=>report('timeout '+($('audioNote0')?.textContent||'')+' '+player?.ctx?.state),12000)
 setInterval(()=>{
  if(finished)return
  const play=$('play0')
  if(!clicked&&play&&!play.disabled){
   if(location.hash==='#rds-1'){
    $('rUpper').click()
    if($('rUpperPage').hidden)return report('RDS2')
   }
   clicked=true;play.click()
  }
  if(!player?.gain)return
  if(!analyser){
   analyser=player.ctx.createAnalyser()
   player.gain.connect(analyser)
   const silent=player.ctx.createGain()
   silent.gain.value=0
   analyser.connect(silent).connect(player.ctx.destination)
  }
  const samples=new Float32Array(analyser.fftSize)
  analyser.getFloatTimeDomainData(samples)
  if(!$('led0')||$('led0').dataset.lock!=='true'||!samples.some(x=>Math.abs(x)>.01))return
  if(!player.reading)return
  if(location.hash==='#estereo-1'&&!shownStereo?.locked)return
  if(location.hash==='#rds-1'&&first===undefined){
   $('gTile0').click()
   if(!$('rViewer').open)return report('galeria')
  }
  first??=player.reading.at
  if(player.reading.at-first>=.5){
   if(location.hash==='#rds-1'){
    if(!$('rViewer').open)return report('janela fechou')
    if(!$('gFocusArt').querySelector('img')?.naturalWidth)return
    $('gClose').click()
   }
   $('mono0').click()
   if($('led0').dataset.lock!=='false')return report('LED mono')
   play.click()
   report(player===null?'OK':'stop')
  }
 },50)
})()
</script>"""


@unittest.skipUnless(shutil.which('google-chrome') and os.getuid()!=0, 'Chrome indisponível')
class BrowserAudio(unittest.TestCase):
    def test_play_both_pages(self):
        app = monitor.Monitor(json.loads(Path('tests/dupla.json').read_text()), lambda _: None, True)
        channel = app.channels[0]
        from test_rds2 import png, transfer
        decoder = radio.BroadcastDecoder(radio.RDSDecoder)
        for i,row in enumerate(transfer(png())):
            decoder.receive(*row,i)
        app.gallery.receive(channel.gallery_key,decoder.completed[0])
        self.addCleanup(channel.audio.stop)
        results = queue.Queue()

        class Local(monitor.handler(app, 'teste')):
            def do_GET(self):
                if self.path=='/start':
                    return self.reply(200, START, 'text/html')
                if self.path.startswith('/probe?'):
                    self.reply(200,b'{}')
                    results.put(unquote(self.path.split('?',1)[1]))
                    return
                super().do_GET()

            def page(self, body):
                super().page(body.replace(b'</body>', PROBE+b'</body>', 1))

        raw = radio.synthetic()
        stop = threading.Event()

        def feed():
            while not stop.is_set():
                m = radio.inspect(raw,channel.audio)
                with app.lock:
                    channel.acquisition.received(os.getpid(),channel.audio)
                    channel.update(m)
                stop.wait(.23)

        thread = threading.Thread(target=feed,daemon=True)
        thread.start()
        self.addCleanup(thread.join,2)
        self.addCleanup(stop.set)
        with monitor.ThreadingHTTPServer(('127.0.0.1',0),Local) as server, \
                tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            threading.Thread(target=server.serve_forever,args=(.05,),daemon=True).start()
            proc = subprocess.Popen(['google-chrome','--headless','--disable-gpu',
                '--no-first-run','--user-data-dir='+folder,'--autoplay-policy=no-user-gesture-required',
                f'http://127.0.0.1:{server.server_port}/start'],stderr=subprocess.DEVNULL)
            try:
                for page in ('Monitor','Modulação','Multicanal','Cascata','Estéreo','RDS'):
                    self.assertEqual(results.get(timeout=20),'OK',page)
                    print('Chrome OK · Escuta e LED · '+page,flush=True)
            finally:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                server.shutdown()
