// Testa a renderização das três páginas e o CSV, sem depender de hardware.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm')
const html=fs.readFileSync('painel.html','utf8')
for(const file of ['painel.html','admin.html']){
 const text=fs.readFileSync(file,'utf8')
 assert.doesNotMatch(text,/rtl[ -]?sdr|R820T|joinville|github|cleziotc|Temperatura do BTV|RF real/i)
 for(const link of ['analiticos','logs','configuracoes','atualizacoes'])assert(text.includes('href="/'+link+'"'))
}
assert.doesNotMatch(html,/\/status|id="status"/)
assert.match(html,/<h2>Histórico do sistema<\/h2>/)
async function test(pathname,viewer=false){
 const nodes={},calls=[]
 let blob,clicked
 class Node{
  constructor(){this.style={setProperty(k,v){this[k]=v}};this.dataset={};this.value='';this.children=[];this.clientWidth=370;this.clientHeight=154}
  set innerHTML(h){this.html=h;for(const m of h.matchAll(/id="([^"]+)"/g))nodes[m[1]]=new Node()}
  get innerHTML(){return this.html}
  get length(){return this.children.length}
  replaceChildren(){this.children=[]}
  append(e){this.children.push(e)}
  add(e){this.append(e)}
  querySelector(){return new Node()}
  getContext(){return new Proxy({},{get:()=>()=>{}})}
  setAttribute(k,v){this[k]=v}
  click(){clicked=this.download}
 }
 new Node().innerHTML=html.split('<script>')[0]
 nodes.account=new Node()
 const state={live:true,read_only:viewer,can_listen:true,indicator:{label:'Ethernet OK - RF OK',level:'ok'},rows:JSON.parse(fs.readFileSync('tests/dupla.json')),box:{resources:{cpu_pct:0,ram_pct:38.6,card_pct:65.2},thermal:{sensors:[{label:'CPU',current:53500}]},ready:true,version:'0.4.0',ip:'192.0.2.1',port:8443},
  channels:[0,1].map(()=>({m:{audio:-20,rf:-24,pilot:-20,rds:-34},active:{audio:'Alerta'},below:{},
   incidents:['active','recent','resolved'].map((state,i)=>({key:['audio','pilot','rf'][i],state,label:'L+R',since:'12:00:10',seconds:130}))}))}
 const common={stations:[[1,1,'<b>FM',88.3],[2,2,'Jovem Pan',91.1]],live:true}
 const data={...common,start:1800000000,end:1800003540,step:1,station:1,
  diagnostics:[['ppm',3,-1,1.2,3],['floor',3,-70,-65,-60]],range:[-1,3],
  rows:[[3,...Array(7).fill([-31,-29,-21]).flat()]],system:[['cpu',1,1,2,3],['ram',1,31,33.5,34],['card',1,15,15,15]],heat:[['cpu',3,61500,63000,1800000180]]}
 const file='1-'+'b'.repeat(32)+'-both-partial.mp3'
 const logs={...common,count:1,recordings:[[file]],rows:[[1800000180,1,'audio','recovery','<img>',15]]}
 const audit={live:true,actors:['fm'],count:1,rows:[{actor:'fm',ts:1800000180,ip:'192.0.2.5',action:'Limites',result:'Sucesso',detail:'<teste> · -35 → -32 dBr',ref:'abcdefghi'}]}
 const document={documentElement:{dataset:{api:'on',display:'off',viewer:viewer?'on':'off'}},getElementById:id=>nodes[id],createElement:()=>new Node(),querySelectorAll:()=>[]}
 const ctx={document,location:{pathname},window:{addEventListener(){}},URLSearchParams,AbortSignal,Blob,devicePixelRatio:1,
  setTimeout(){},clearTimeout(){},setInterval(){},URL:{createObjectURL(b){blob=b;return 'blob:x'}},Option:class{},
  fetch:async url=>{calls.push(url);return {ok:true,json:async()=>url==='/state'?state:url.includes('/logs')?logs:url.includes('/audit')?audit:data}}}
 vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],ctx)
 await new Promise(done=>setImmediate(done))
 assert.equal(nodes.mode.textContent,'Ethernet OK - RF OK')
 assert.equal(nodes.releaseNotice.hidden,true)
 ctx.boxInfo({...state.box,update_tag:'v0.4.1'})
 assert.equal(nodes.releaseNotice.hidden,false)
 assert.equal(nodes.releaseTag.textContent,'v0.4.1')
 assert.equal(nodes.releaseLink.hidden,viewer)
 ctx.boxInfo(state.box)
 assert.equal(nodes.releaseNotice.hidden,true)
 if(pathname==='/'){
  assert.equal(nodes.sysTempValue.textContent,'53,5 °C')
  assert.equal(nodes.sysRamValue.textContent,'38,6%')
  assert.equal(nodes.sysCpuValue.textContent,'0,0%')
  assert.equal(nodes.sysCardValue.textContent,'65,2%')
  assert.equal(nodes.sysCardBar.style.width,'65.2%')
  assert.equal(nodes.status,undefined)
  assert.match(nodes.stack0.html,/inc active/)
  assert.match(nodes.stack1.html,/inc recent/)
  assert.match(nodes.stack0.html,/inc resolved/)
  assert.match(nodes.stack0.html,/<small>Duração<\/small><time/ )
  assert.equal(nodes.duration0audio.textContent,'00:02:10')
  assert.deepEqual(calls,['/state'])
  assert.match(nodes.play0.title,/Ouvir Classic Pan/)
  assert.equal(nodes.bar0.hidden,true)
  if(viewer){
   assert.equal(nodes['0audiolimit'],undefined)
   assert.equal(nodes['0audiotime'],undefined)
   assert.equal(nodes['0audiodelay'].textContent,'10 s')
   assert.equal(nodes['0audioout'].textContent,'-35 dBr')
   await nodes.save.onclick()
   assert.deepEqual(calls,['/state'])
  }
  assert.equal(nodes.stationRT0.textContent,'—')
  const rt='<img src=x> Música'.padEnd(64,'A')
  state.channels[0].rds_text={ps:'CLASSICP',rt}
  ctx.show(state.channels)
  assert.equal(nodes.stationPS0.textContent,'CLASSICP')
  assert.equal(nodes.stationRT0.textContent,rt)
  assert.equal(nodes.stationRT1.textContent,'—')
  assert.equal(nodes.stationRT0.html,undefined)
  state.channels[0].rds_text={ps:'PAN'}
  ctx.show(state.channels)
  assert.equal(nodes.stationRT0.textContent,'—')
  assert.equal(nodes.stationPS0.textContent,'PAN')
  delete state.channels[0].rds_text
  ctx.show(state.channels)
  assert.equal(nodes.stationPS0.textContent,'—')
  const previousFetch=ctx.fetch
  await testAudio(ctx,nodes,state)
  ctx.fetch=previousFetch
  const c={m:{floor:-70},carrier:{status:'stable',hz:176.6,ppm:2,spread:15}}
  ctx.paintCarrier(c,0)
  nodes.ppm0.current=c
  assert.equal(nodes.ppm0.textContent,'+2,00 ppm')
  await nodes.ppm0.onclick()
  await new Promise(done=>setImmediate(done))
  assert.equal(nodes.freqPanel0.hidden,false)
  assert.equal(nodes.dfmeasured0.textContent,'88,300177 MHz')
  assert.equal(nodes.dffloor0.textContent,'-70,0 dBFS/1 kHz')
  assert.equal(nodes.dflowest0.textContent,'-1,00 ppm')
  assert.equal(nodes.dfhighest0.textContent,'+3,00 ppm')
  assert.equal(nodes.dfcpu0.textContent,'—')
  ctx.paintCarrier({...c,acquisition:{receiving:true,cpu:12.3,blocks:5,gaps:0,age:0.1,discarded:0,missing:0}},0)
  assert.equal(nodes.dfcpu0.textContent,'12,3%')
  assert.equal(nodes.dfstream0.textContent,'Recebendo')
  ctx.paintCarrier({error:'USB',acquisition:{receiving:false,reason:'Fluxo I/Q interrompido',gaps:1,missing:400}},0)
  assert.equal(nodes.dfstream0.textContent,'Interrompida')
  assert.equal(nodes.dfmissing0.textContent,'400')
  assert.equal(nodes.dfreason0.textContent,'Fluxo I/Q interrompido')
  ctx.paintCarrier({m:{},carrier:{status:'low'}},0)
  assert.equal(nodes.ppm0.textContent,'— ppm')
  assert.equal(nodes.dfquality0.textContent,'RF baixa')
  nodes.ppm0.onclick()
  assert.equal(nodes.freqPanel0.hidden,true)
 }else{
  assert.equal(nodes.play0,undefined)
  assert.equal(nodes.monitor.hidden,true)
  assert.notEqual(nodes.archiveStatus.className,'bad')
  if(pathname==='/logs'){
   assert.match(nodes.records.html,/Duração · 00:00:15/)
   assert.match(nodes.records.html,/&lt;img&gt;/)
   assert.match(nodes.records.html,/&lt;b&gt;FM/)
   assert.match(nodes.records.html,/Ouvir início e retorno · parcial/)
   assert.equal(ctx.clipLinks(['../token']), '')
   const dialog=nodes.clipDialog,audio=nodes.clipPlayer
   dialog.showModal=()=>dialog.open=true
   audio.play=async()=>{audio.played=true}
   ctx.AbortController=AbortController
   ctx.clipPlayer()
   const prev=ctx.fetch
   ctx.fetch=async(url,opts)=>{
    assert.equal(url,'/api/recording?file='+file)
    assert.equal(opts.headers['X-FM-Panel'],'1')
    return {ok:true,blob:async()=>new Blob(['abc'])}
   }
   const row={children:[null,{firstChild:{textContent:'FM'}},null,{textContent:'RF'}],querySelector:()=>({innerText:'12:00'})}
   await nodes.records.onclick({target:{dataset:{clip:file},closest:()=>row,textContent:'▶ Ouvir início'}})
   assert(dialog.open&&audio.played)
   assert.equal(audio.src,nodes.clipDownload.href)
   assert.equal(nodes.clipDownload.download,'sentinela-'+file)
   ctx.fetch=prev
   assert.equal(nodes.next.disabled,true)
   assert.equal(nodes.failureTime.hidden,true)
   nodes.station.value='1'
   nodes.metric.value='audio'
   logs.failure_time={seconds:87,active:false,partial:false}
   await nodes.reloadData.onclick()
   assert.equal(nodes.failureTime.hidden,false)
   assert.equal(nodes.failureDuration.textContent,'00:01:27')
   assert.equal(nodes.failureInfo.hidden,true)
   nodes.metric.value=''
   logs.failure_time={seconds:360001,active:true,partial:true}
   await nodes.reloadData.onclick()
   assert.equal(nodes.failureDuration.textContent,'100:00:01')
   assert.match(nodes.failureInfo.textContent,/parcial.*em andamento.*simultâneas/)
   nodes.station.value='0'
   await nodes.reloadData.onclick()
   assert.equal(nodes.failureTime.hidden,true)
   assert.equal(nodes.failureInfo.hidden,true)
   nodes.station.value='1'
   logs.failure_time={seconds:0}
   await nodes.reloadData.onclick()
   assert.equal(nodes.failureDuration.textContent,'00:00:00')
   const previous=ctx.fetch
   let pdfUrl
   ctx.fetch=async url=>{pdfUrl=url;return {ok:true,headers:{get:k=>k==='Content-Type'?'application/pdf':'attachment; filename="sentinela.pdf"'},blob:async()=>new Blob(['%PDF-'])}}
   nodes.metric.value='audio'
   nodes.kind.value='alert'
   nodes.order.value='asc'
   nodes.hours.value='168'
   await nodes.exportPDF.onclick()
   assert.equal(pdfUrl,'/api/logs.pdf?hours=168&order=asc&station=1&metric=audio&kind=alert')
   assert.equal(clicked,'sentinela.pdf')
   nodes.pdfScope.value='all'
   await nodes.exportPDF.onclick()
   assert.equal(pdfUrl,'/api/logs.pdf?hours=2160&order=asc')
   assert.equal(nodes.station.value,'1')
   const pdfFetch=ctx.fetch
   ctx.fetch=previous
   if(viewer)assert.equal(nodes.auditTab.onclick,undefined)
   else{
    nodes.action.value='Limites'
    await nodes.auditTab.onclick()
    ctx.fetch=pdfFetch
    await nodes.exportPDF.onclick()
    assert.equal(pdfUrl,'/api/audit.pdf?hours=168&order=asc&action=Limites')
    ctx.fetch=previous
    assert.equal(nodes.failureTime.hidden,true)
    assert.match(calls.at(-1),/api\/audit.*action=Limites/)
    assert.equal(nodes.radioLegend.hidden,true)
    assert.match(nodes.records.html,/&lt;teste&gt; · -35 → -32 dBr/)
    assert.match(nodes.records.html,/192.0.2.5/)
    assert.match(nodes.records.html,/Sessão · abcdefghi/)
    await nodes.radioTab.onclick()
    assert.equal(nodes.failureTime.hidden,false)
    assert.equal(nodes.radioLegend.hidden,false)
    assert.match(nodes.records.html,/Duração · 00:00:15/)
   }
  }else{
   assert.equal(nodes.signalPlots.children.length,9)
   assert.match(nodes.signalPlots.children[1].html,/Desvio estimado/)
   assert.match(nodes.signalPlots.children[2].html,/Piso espectral/)
   assert.equal(nodes.heatPlots.children.length,4)
   nodes.exportData.onclick()
   assert.equal(clicked,'sentinela-analiticos.csv')
   assert.match(await blob.text(),/Desvio estimado.*1,2/)
   assert.match(await blob.text(),/Piso espectral.*-70/)
   assert.match(await blob.text(),/Uso da RAM.*33,5/)
   assert.match(await blob.text(),/"61,5";"";"63,0"/)
  }
 }
 console.log('Interface OK · '+pathname)
}
async function testAudio(ctx,nodes,state){
 const contexts=[],requests=[]
 const flush=()=>new Promise(done=>setImmediate(done))
 ctx.AbortController=AbortController
 ctx.window.AudioContext=class{
  constructor(){contexts.push(this);this.currentTime=10;this.starts=[]}
  createGain(){
   this.gain={setTargetAtTime(value){this.value=value}}
   return {gain:this.gain,connect(){}}
  }
  async resume(){}
  async close(){this.closed=true}
  createBuffer(ch,n,hz){
   assert([1,2].includes(ch));assert.equal(hz,32000);assert.equal(n,8000)
   const a=this.channels=Array.from({length:ch},()=>new Float32Array(n))
   this.samples=a[0]
   return {getChannelData:i=>a[i],duration:n/hz}
  }
  createBufferSource(){return {connect(){},start:at=>this.starts.push(at)}}
 }
 ctx.fetch=async (url,opts)=>{
  if(url==='/state')return {ok:true,json:async()=>state}
  assert.equal(opts.headers['X-FM-Panel'],'1')
  const r={url,signal:opts.signal,mode:opts.headers['X-FM-Audio']}
  requests.push(r)
  return {ok:true,body:new ReadableStream({start(controller){
   r.push=data=>controller.enqueue(data)
   opts.signal.addEventListener('abort',()=>controller.error(Error()))
  }})}
 }
 nodes.play0.onclick()
 await flush()
 const first=requests[0]
 assert.equal(first.url,'/api/audio/1')
 const bytes=new Uint8Array(32000)
 bytes[16001]=192
 first.push(bytes.slice(0,17))
 first.push(bytes.slice(17))
 await flush()
 assert.deepEqual(contexts[0].starts,[10.2,10.45])
 assert.equal(contexts[0].samples[0],-.5)
 assert.equal(nodes.audioNote0.textContent,'Ao vivo · Mono')
 nodes.volume0.value='23';nodes.volume0.oninput()
 assert.equal(contexts[0].gain.value,.23)
 nodes.play1.onclick()
 await flush()
 assert(first.signal.aborted&&contexts[0].closed)
 assert.equal(nodes.bar0.hidden,true)
 assert.equal(requests[1].url,'/api/audio/2')
 assert.equal(contexts[1].gain.value,.4)
 nodes.play1.onclick()
 assert(requests[1].signal.aborted&&contexts[1].closed)
 nodes.play0.onclick()
 await flush()
 assert.equal(contexts[2].gain.value,.23)
 state.channels[0].m=null
 await ctx.refresh()
 assert(nodes.play0.disabled&&contexts[2].closed)
 assert.equal(nodes.bar0.hidden,true)
 // Quadro FM41 fragmentado, relógio de saída atrasado e comutação local.
 state.channels[0].m={audio:-21,rf:-25,pilot:-22,rds:-34}
 state.channels[0].modulation={total:85,peak:85,limit:110,hold:3,trim:0}
 await ctx.refresh()
 let tick
 ctx.requestAnimationFrame=fn=>{tick=fn;return 42}
 ctx.cancelAnimationFrame=()=>{tick=null}
 ctx.performance={now:()=>100}
 ctx.console={warn(){}}
 const old=ctx.fetch
 ctx.fetch=async(...a)=>({...await old(...a),headers:{get:()=>a[1].headers['X-FM-Audio']}})
 nodes.play0.onclick()
 await flush()
 const stream=requests.at(-1),audio=contexts.at(-1)
 const frame=new Uint8Array(32188),v=new DataView(frame.buffer)
 v.setInt16(188,8192,true);v.setInt16(16188,8192,true)
 v.setUint32(0,0x464d3431);v.setUint16(4,3,true)
 for(let j=0;j<10;j++){
  v.setFloat32(8+16*j,-17-j,true)
  v.setFloat32(12+16*j,-24,true)
  v.setFloat32(16+16*j,75-j,true)
  v.setFloat32(20+16*j,-50,true)
 }
 stream.push(frame.slice(0,3));stream.push(frame.slice(3,190));stream.push(frame.slice(190))
 await flush()
 assert.deepEqual(audio.starts,[10.2])
 assert.equal(audio.channels[0][0],.5)
 assert.equal(audio.channels[1][0],0)
 audio.currentTime=10.3
 let output=10.11
 audio.getOutputTimestamp=()=>({contextTime:output,performanceTime:100})
 tick()
 assert.equal(nodes.led0.dataset.lock,'false')
 output=10.204;tick()
 assert.equal(nodes.led0.dataset.lock,'true')
 assert.equal(nodes.mv0.textContent,'100,0%')
 nodes.mono0.onclick()
 assert.equal(nodes.led0.dataset.lock,'false')
 nodes.stereo0.onclick()
 output=10.23;tick()
 assert.equal(nodes.led0.dataset.lock,'true')
 assert.equal(nodes['0audiovalue'].textContent,'-17,0 dBr')
 assert.equal(nodes.mv0.textContent,'100,0%')
 output=10.26;tick()
 assert.equal(nodes.led0.dataset.lock,'false')
 assert.match(nodes.audioNote0.textContent,/Mono/)
 assert.equal(requests.length,4)
 for(let k=0;k<8;k++)stream.push(frame)
 await flush()
 assert(!stream.signal.aborted&&requests.length===4)
 stream.push(new Uint8Array(32188))
 await flush()
 assert(stream.signal.aborted)
 assert.equal(requests.length,5)
 const backup=requests.at(-1)
 assert.equal(backup.mode,undefined)
 backup.push(bytes)
 await flush()
 assert.equal(nodes.audioNote0.textContent,'Ao vivo · Mono')
 assert.equal(audio.samples[0],-.5)
 assert.equal(nodes.led0.dataset.lock,'false')
 nodes.play0.onclick()
 assert(!tick&&backup.signal.aborted)
 console.log('Escuta OK · troca, volume, blocos fragmentados, estéreo, LED e relógio de saída')
}
test('/').then(()=>test('/',true)).then(()=>test('/analiticos',true)).then(()=>test('/logs',true)).then(()=>test('/logs')).catch(e=>{console.error(e);process.exitCode=1})

// A imagem do Actions dispõe de Chrome. Exercita os gráficos e os filtros
// em janelas reais com as mesmas respostas que o navegador recebe do serviço.
function verifyChrome(){
 const {spawnSync,execFileSync}=require('node:child_process')
 const os=require('node:os'),path=require('node:path')
 const chrome=['google-chrome','chromium'].find(bin=>spawnSync(bin,['--version']).status===0)
 if(!chrome||process.getuid?.()===0)return
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'fm-web-'))
 try{
  for(const [page,size,viewer=false] of [['/','1366,900'],['/','390,850'],['/','390,850',true],['/','1366,900',true],['/analiticos','390,850',true],['/logs','1280,720',true],['/logs','1280,720'],['/logs','390,850']]){
   const file=path.join(dir,'page.html')
   const mock=`<script>
    window.fetch=async url=>({ok:true,headers:{get:()=>null},json:async()=>{
     const stations=[[1,1,'Classic Pan',88.3],[2,2,'Jovem Pan',91.1]]
     const rows=${fs.readFileSync('tests/dupla.json','utf8')}
     const incidents=['active','recent','resolved'].map((state,i)=>({key:['audio','rf','pilot'][i],state,label:'Falha',since:'10:10:10',seconds:10}))
     if(url==='/state')return {box:{ready:true,version:'0.1.1',update_tag:'v0.1.10',ip:'192.0.2.1',port:8443,resources:{cpu_pct:100,ram_pct:38.6,card_pct:37.5},thermal:{sensors:[{label:'CPU',current:60000}]}},live:true,read_only:${viewer},can_listen:true,indicator:{label:'Ethernet OK - RF OK',level:'ok'},rows,channels:rows.map(()=>({incidents,rds_text:{ps:'CLASSICP',rt:'W'.repeat(64)},at:'29/12 21:34:39',active:{audio:'Alerta'},below:{},m:{audio:-40,rf:-24,pilot:-25,rds:-37}}))}
     if(url.startsWith('/api/audit'))return {live:true,actors:['fm'],count:1,rows:[{actor:'fm',ts:1800000180,ip:'192.0.2.5',action:'Expiração',result:'Sucesso',detail:'15 minutos de inatividade',ref:'01ab23cd45ef67ab'}]}
     if(url.startsWith('/api/logs'))return {live:true,stations,count:1,failure_time:{seconds:87},rows:[[1800000100,1,'rf','alert','RF baixa']]}
     return {live:true,stations,station:1,start:1800000000,end:1800003540,step:1,rows:[[0,...Array(7).fill([-40,-30,-20]).flat()]],system:[['cpu',1,1,2,3],['ram',1,31,33.5,34],['card',1,15,15,15]],heat:[['cpu',1,61000,63100,1800000080]]}
    }})
    window.addEventListener('error',e=>document.body.dataset.problem=e.message)
    const auditTest=!${viewer}&&innerWidth>700
    if('${page}'==='/logs')setTimeout(()=>{
     const station=document.getElementById('station')
     station.value='1'
     station.dispatchEvent(new Event('change'))
     if(auditTest)setTimeout(()=>document.getElementById('auditTab').click(),50)
    },100)
    setTimeout(()=>{
     const q=sel=>document.querySelectorAll(sel).length
     const route='${page}'
     const strip=document.querySelector('#systemStrip')
     const metricsOK=strip.offsetWidth>0&&strip.textContent.includes('60,0 °C')&&strip.textContent.includes('100,0%')&&strip.textContent.includes('38,6%')&&strip.textContent.includes('37,5%')
     const radioText=document.getElementById('stationRT0')
     const ok=route==='/'?metricsOK&&radioText.textContent.length===64&&radioText.scrollWidth<=radioText.clientWidth+1&&
       document.getElementById('stationPS0').textContent==='CLASSICP'&&q('.listen:enabled')===2&&q('.inc.active')===2&&q('.inc')===6&&document.getElementById('archive').hidden:
       route==='/logs'?document.getElementById('exportPDF').offsetWidth>0&&document.getElementById('pdfScope').offsetWidth>0&&q('#records .logrow')===1&&q('#station option')===3&&
        (!${viewer}||document.getElementById('logTabs').hidden)&&
        (auditTest?document.getElementById('records').textContent.includes('Expiração')&&document.getElementById('failureTime').hidden:
         document.getElementById('failureTime').offsetWidth>0&&document.getElementById('failureDuration').textContent==='00:01:27'):
       q('canvas')===11&&document.querySelector('canvas').width>100&&q('#station option')===2
     const restricted=['#configLink','#updatesLink','.savebar'].every(sel=>getComputedStyle(document.querySelector(sel)).display==='none')
     const accessOk=restricted===${viewer}&&(route!=='/'||q('.range')===(${viewer}?0:8))
     const logout=document.querySelector('#logout')
     const notice=document.getElementById('releaseNotice')
     const link=document.getElementById('releaseLink')
     const notified=notice.offsetWidth>0&&notice.textContent.includes('v0.1.10')&&link.hidden===${viewer}
     const withSession=notified&&logout.offsetWidth>0&&logout.getBoundingClientRect().right<=innerWidth&&document.getElementById('idleNote').hidden
     document.body.dataset.result=String(ok&&withSession&&accessOk&&!document.body.dataset.problem&&document.documentElement.scrollWidth<=innerWidth+1)
    },300)
   </script>`
   const session=fs.readFileSync('admin.html','utf8').split('<template id="account">')[1].split('</template>')[0]
    .replaceAll('@USER@',viewer?'plantao':'fm').replace('@PAGE@','demo').replace('@IDLE@','900000')
   const doc=html.replace('</header>',()=>session+'</header>').replace('data-api="off"',viewer?'data-api="on" data-viewer="on"':'data-api="on"').replaceAll('location.pathname',JSON.stringify(page))
   fs.writeFileSync(file,doc.replace('<script>',()=>mock+'<script>'))
   const out=execFileSync(chrome,['--headless','--disable-gpu','--no-first-run','--user-data-dir='+dir+'/profile',
      '--window-size='+size,'--virtual-time-budget=750','--dump-dom','file://'+file],{encoding:'utf8',timeout:30000,stdio:['ignore','pipe','pipe']})
   assert(out.includes('data-result="true"'),page+' '+out.match(/<body[^>]*>/)?.[0]+' '+out.match(/id="archiveStatus"[^>]*>[^<]*/)?.[0])
   console.log('Chrome OK · '+page+' · '+size+(viewer?' · consulta':' · admin'))
  }
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}
verifyChrome()
