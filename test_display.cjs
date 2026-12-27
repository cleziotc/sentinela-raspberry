// Executa o ciclo HDMI completo sem injetar comandos no receptor.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const html=fs.readFileSync('painel.html','utf8')
const source=html.split('<script>')[1].split('</script>')[0]
const nodes={}
class Node{
 constructor(){this.attrs={};this.textContent=''}
 set innerHTML(s){
  this.html=s
  for(const m of s.matchAll(/id="([^"]+)"/g))nodes[m[1]]=new Node()
 }
 setAttribute(k,v){this.attrs[k]=v}
 getAttribute(k){return this.attrs[k]}
}
const holder=new Node()
holder.innerHTML=html.split('<script>')[0]
const document={documentElement:{dataset:{api:'on',display:'on'}},body:{replaceChildren(el){nodes.screen=el}},
 getElementById:id=>nodes[id],createElement:()=>new Node()}
const box={ip:'192.168.1.101',port:8443,ready:true,version:'0.3.1',thermal:{ts:1,
 sensors:['CPU','DDR'].map((label,i)=>({label,current:i?63400:61800,peak:73400,at:1734859500,trips:{passive:85000}}))}}
const rows=JSON.parse(fs.readFileSync('tests/dupla.json'))
const incidents=['audio','pilot','rds','rf','sdr'].map((key,i)=>({key,label:'Alarme',state:i<3?'active':i===3?'recent':'resolved',since:'11:52:20',until:i<3?null:'11:52:42',seconds:i<3?41:22}))
const channels=[0,1].map(()=>({m:{rf:-16.3,pilot:-44.1,audio:-42.7,rds:-58.1},below:{},active:{audio:'Alarme',pilot:'Alarme',rds:'Alarme'},incidents}))
const indicator={label:'Ethernet OK - RF OK',level:'ok'}
let headers,poll,offline=false,reloaded=false
const controller={document,AbortSignal,setTimeout:fn=>poll=fn,location:{reload(){reloaded=true}},
 fetch:async (url,opts)=>{headers=opts.headers;assert.equal(url,'/state');return {ok:!offline,json:async()=>({box,rows,channels,indicator})}}}
const ctx=vm.createContext(controller)
vm.runInContext(source,ctx)
async function run(){
 await new Promise(done=>setImmediate(done))
 const main=nodes.screen
 const first=main.html
 assert(first?.includes('3 ALERTAS'),main.textContent)
 assert.equal((first.match(/id="elapsed/g)||[]).length,10)
 assert.equal((first.match(/class="pulse"/g)||[]).length,6)
 assert.doesNotMatch(first,/input|button|href=/)
 assert.match(first,/192.168.1.101:8443/)
 assert.match(first,/Ethernet OK - RF OK/)
 assert.match(nodes.tvheat.html,/61,8 °C/)
 assert.equal(nodes.val0rf.textContent,'-16,3 dBFS')
 assert.equal(nodes.elapsed0audio.textContent,'00:00:41')
 assert.equal(ctx.hdDuration(360001),'100:00:01')
 assert.equal(headers['X-FM-HDMI'],undefined)
 box.resources={cpu_pct:78.3,ram_pct:43.7,card_pct:21.5}
 incidents[0].seconds++
 await poll()
 assert.equal(headers['X-FM-HDMI'],'painted')
 assert.match(nodes.tvheat.html,/78,3%/)
 assert.match(nodes.tvheat.html,/43,7%/)
 assert.match(nodes.tvheat.html,/21,5%/)
 assert.equal(nodes.elapsed0audio.textContent,'00:00:42')
 assert.equal(main.html,first)
 incidents[0].marks=[{bot:1,target:'group',mode:'ack'}]
 await poll()
 assert.match(main.html,/ALERTA · CIENTE/)
 assert.match(main.html,/3 ALERTAS/)
 box.update_tag='v0.3.10'
 await poll()
 assert.match(main.html,/Atualização disponível · v0.3.10/)
 assert.match(main.html,/3 ALERTAS/)
 assert.match(main.html,/192.168.1.101:8443/)
 assert.doesNotMatch(main.html,/input|button|href=/)
 box.update_tag=null
 await poll()
 assert.doesNotMatch(main.html,/Atualização disponível/)
 assert.match(main.html,/Monitor de transmissão/)
 assert.equal(nodes.elapsed0audio.textContent,"00:00:42")
 channels[0].incidents=[]
 channels[0].active={}
 channels[0].m=null
 channels[1].below={rf:1}
 rows[0].name='<img onerror="x">'
 indicator.label='Sem Ethernet - Aguardando RF'
 indicator.level='bad'
 box.ready=false
 await poll()
 assert.match(main.html,/&lt;img/)
 assert.doesNotMatch(main.html,/<img/)
 assert.match(main.html,/Sem Ethernet - Aguardando RF/)
 assert.equal(nodes.val0audio.textContent,'—')
 assert.equal(nodes.val1audio.textContent,'—')
 assert.equal(nodes.bar1audio.getAttribute('width'),'0')
 assert.equal((main.html.match(/id="elapsed/g)||[]).length,5)
 channels[1].incidents=[]
 box.thermal=null
 await poll()
 assert.doesNotMatch(main.html,/Eventos e alertas/)
 assert.match(nodes.tvheat.html,/Sem leitura/)
 rows.push(...JSON.parse(fs.readFileSync('presets.json')).slice(2))
 channels.push(...rows.slice(2).map(()=>({m:{rf:-28,pilot:-23,audio:-8,rds:-32},below:{},active:{},incidents})))
 rows.forEach(r=>r.enabled=true)
 await poll()
 assert.match(main.html,/CANAL 04/)
 assert.match(main.html,/Ciente · Áudio/)
 assert.match(nodes.val3rf.textContent,/28/)
 assert.equal((main.html.match(/id="bar/g)||[]).length,16)
 rows[1].enabled=false
 await poll()
 assert.doesNotMatch(main.html,/CANAL 02/)
 assert.match(main.html,/CANAL 04/)
 rows[0].enabled=rows[2].enabled=false
 await poll()
 assert.match(main.html,/Emissora 04/)
 assert.doesNotMatch(main.html,/Emissora 03/)
 rows[3].enabled=false
 await poll()
 assert.match(main.html,/Ative as emissoras/)
 offline=true
 await poll()
 assert.match(main.textContent,/Reconectando/)
 offline=false
 await poll()
 box.version='0.3.2'
 await poll()
 assert(reloaded)
 console.log('HDMI OK · dez ocorrências, relógios, suspensão, rede e recarga')
}
run()

// A imagem Ubuntu do GitHub Actions inclui Chrome. Exercita SVG e CSS no navegador.
function browserTest(){
 const {spawnSync,execFileSync}=require('node:child_process')
 const os=require('node:os'),path=require('node:path')
 const chrome=['google-chrome','chromium'].find(bin=>spawnSync(bin,['--version']).status===0)
 if(!chrome || process.getuid?.()===0){
  console.log('Sem Chrome disponível nesta bancada. Teste do DOM simulado concluído separadamente.')
 }
 const temp=fs.mkdtempSync(path.join(os.tmpdir(),'sentinela-'))
 try{
  const file=path.join(temp,'tv.html')
  const state=JSON.stringify({box:{...box,update_tag:'v0.1.10',resources:{cpu_pct:100,ram_pct:13.8,card_pct:16.4}},channels,rows,indicator})
  const setup=`<script>
  window.fetch=async()=>({ok:true,json:async()=>(${state})})
  setTimeout(()=>{
   const tv=document.querySelector('#hdmi>svg')
   const elapsed=document.querySelectorAll('[id^="elapsed"]')
   const rect=tv?.getBoundingClientRect()
   const fits=rect&&Math.abs(rect.width-innerWidth)<2&&Math.abs(rect.height-innerHeight)<2&&
    Array.from(tv.querySelectorAll('text')).every(el=>{
     const r=el.getBoundingClientRect()
     return r.left>=0&&r.top>=0&&r.bottom<=innerHeight&&r.right<=innerWidth
    })
   const pulse=document.querySelectorAll('#hdmi .pulse')
   // Conferir a geometria real dos rótulos, números e trilhos, não só os limites da TV.
   const cards=Array.from(document.querySelectorAll('#tvheat > g'))
   const separates=card=>{
    const [label,value]=Array.from(card.querySelectorAll('text'),el=>el.getBBox())
    const [frame,track,fill]=Array.from(card.querySelectorAll('rect'),el=>el.getBBox())
    return label.x>=12&&label.x+label.width+10<=value.x&&value.x+value.width<=frame.width-12&&
      Math.max(label.y+label.height,value.y+value.height)+4<=track.y&&
      track.x>=12&&track.x+track.width<=frame.width-12&&track.y+track.height<=frame.height-6&&
      fill.x===track.x&&fill.y===track.y&&fill.height===track.height&&fill.width<=track.width
   }
   const metricsOK=cards.length===4&&cards.every(separates)&&cards.every(card=>{
    const [label,value]=card.querySelectorAll('text')
    const original=value.textContent
    card.style.fontFamily='"DejaVu Sans",sans-serif'
    value.textContent='Sem leitura'
    const fallback=separates(card)
    value.textContent='100,0 °C'
    const max=separates(card)
    value.textContent=original
    return fallback&&max
   })
   const notice=document.getElementById('tvUpdate').getBBox()
   const clear=notice.x>348&&notice.x+notice.width<798
   const ok=clear&&fits&&metricsOK&&elapsed.length===10&&pulse.length===6&&getComputedStyle(pulse[0]).animationName==='signal'
     && !document.querySelector('input,button,a')&&document.querySelector('#bar0rf').getBBox().width>0
   document.body.setAttribute('data-verified',String(ok))
   if(!ok)document.body.setAttribute('data-diagnostic',[innerWidth,innerHeight,rect?.width,rect?.height,
      elapsed.length,pulse.length,pulse[0]&&getComputedStyle(pulse[0]).animationName,
      document.querySelector('#bar0rf')?.getBBox().width,!!document.querySelector('input,button,a'),!!fits,metricsOK].join('/'))
  },150)
  </script>`
  new vm.Script(setup.split('<script>')[1].split('</script>')[0])
  if(!chrome || process.getuid?.()===0)return
  const page=html.replace('data-api="off"','data-api="on"').replace('data-display="off"','data-display="on"')
  fs.writeFileSync(file,page.replace('<script>',setup+'<script>'))
  for(const size of ['1920,1080','1366,768','1280,720','1024,768']){
   const result=execFileSync(chrome,['--headless','--disable-gpu','--no-first-run','--user-data-dir='+temp+'/user',
    '--window-size='+size,'--virtual-time-budget=700','--dump-dom','file://'+file],
    {encoding:'utf8',timeout:30000,stdio:['ignore','pipe','pipe']})
   assert(result.includes('data-verified="true"'),'Conferir SVG do HDMI em '+size+' '+(result.match(/data-diagnostic="[^"]*"/)?.[0]||result.slice(-220)))
   console.log('Chrome HDMI OK · '+size)
  }
 }finally{fs.rmSync(temp,{recursive:true,force:true})}
}
browserTest()
