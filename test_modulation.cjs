// Valida o JS servido, o desenho e a seleção por slot sem dependências no CI.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm')
const panel=fs.readFileSync('painel.html','utf8')
const page=fs.readFileSync('modulacao.html','utf8')
const code=page.split('<script>')[1].split('</script>')[0].replace('// SHARED LISTEN',
 panel.split('// BEGIN LISTEN')[1].split('// END LISTEN')[0])
const noop=()=>{}
const canvas=process.env.FM_TEST_CANVAS?require('@napi-rs/canvas'):null
const stub=new Proxy({createImageData:(w,h)=>({data:new Uint8Array(w*h*4)}),measureText:s=>({width:s.length*12}),createLinearGradient:()=>({addColorStop:noop})},{get:(o,k)=>o[k]||noop})
const nodes={},images={}
class Element{
 constructor(){this.style={setProperty:noop};this.children=[];this.dataset={}}
 set innerHTML(html){for(const [,id] of html.matchAll(/id="([^"]+)"/g))nodes[id]=Object.assign(new Element(),{id})}
 getContext(){return canvas?(images[this.id]=canvas.createCanvas(this.width,this.height)).getContext('2d'):stub}
 removeAttribute(k){delete this[k]}
 setAttribute(k,v){this[k]=v}
 append(el){this.children.push(el)}
 replaceChildren(){this.children=[]}
 add(){}
 showModal(){this.open=true}
 close(){this.open=false}
}
new Element().innerHTML=page.split('<script>')[0]
for(const [,id,w,h] of page.matchAll(/<canvas id="(\w+)" width="(\d+)" height="(\d+)"/g)){
 const node=nodes[id]
 node.width=+w;node.height=+h
 node.getContext=()=>canvas?(images[id]=canvas.createCanvas(node.width,node.height)).getContext('2d'):stub
}
nodes.graphBox.clientWidth=732;nodes.times.clientWidth=1872
const stations=[{slot:1,name:'Classic Pan',mhz:88.3,enabled:true},{slot:4,name:'107 FM',mhz:107.5,enabled:true}]
const data={slot:1,stations,identity:'a',live:true,can_listen:true,gain:32.8,
 settings:{limit:110,power_limit:8,us:75,trim:0,hold:3},current:{total:102.2,robust:103.1,peak:108.3,positive:76.6,negative:-76,quality:'Alta',injection:[9,3.2,2.4,2.3,2.1]},
 analysis:{power:7.8,seconds:60,
  history:Array.from({length:240},(_,i)=>[59.75-i/4,7.4-.3*Math.sin(i*.046)-.08*Math.cos(i*.2)]),
  times:[{limit:100,seconds:12.4,percent:20.67,marks:'1000101100'.repeat(24)},
         {limit:110,seconds:.8,percent:1.33,marks:'001'+'0'.repeat(36)+'1'}]},
 signal:{audio:-9.6,rf:-16.8,clip:0},carrier:{ppm:1.41},acquisition:{receiving:true,gaps:0},
 series:Array.from({length:240},(_,i)=>[59.75-i/4,i===90?null:95+Math.sin(i*1.74)*5+9*Math.sin(i*.4),[9,3.2,2.4,2.3,2.1].map(v=>v+Math.sin(i*.1)*.2)])}
const multiData={live:true,read_only:true,can_listen:true,channels:['Classic Pan','Jovem Pan','Nativa','89 FM'].map((name,i)=>({
 slot:i+1,mhz:[88.3,91.1,103.1,89.5][i],name,settings:data.settings,
 status:['Normal','Contagem','Em alerta','Falha'][i],seconds:i===0?60:i===3?0:32,power:i===0?7.8:null,ppm:i===3?null:.18,
 signal:i===3?null:data.signal,current:i===3?{quality:'Sem leitura'}:data.current,
 spectrum:i===3?null:Array.from({length:401},(_,j)=>-65+15*Math.sin(j))
}))}
const encoded=Buffer.from(Array.from({length:3201},(_,k)=>k===760?158:Math.round(50+20*Math.sin(k)))).toString('base64')
const waterData={...data,lr:[-8.5,-10.6],power:7.5,cascade:{base:0,lines:[[1,encoded],[2,encoded]]}}
const phaseRow={serial:41,locked:true,us:75,rho:.85,balance:-1.2,mono:-.4,peaks:[-5.8,-7,-6.2,-15.4],
 scope:Buffer.from(Array.from({length:1920},(_,k)=>k%2?63*Math.sin(k/8)+24*Math.cos(k/9):14*Math.cos(k/9)+15*Math.sin(k/19))).toString('base64'),
 wave:Buffer.from(Array.from({length:200},(_,k)=>(k%2?1:-1)*(12+12*Math.cos(k*.3)+26*Math.abs(Math.sin(k*3))))).toString('base64')}
const stereoData={...data,spectrum:multiData.channels[0].spectrum,power:7.5,
 stereo:{last:5000000,rows:Array.from({length:20},(_,i)=>({...phaseRow,id:(1+i)*250000,serial:i+22}))}}
const service={last:'2A',ps:'CLASSICP',pi:0xb301,rt:'A'.repeat(64),format:'2A',flag:'A',pty:10,ta:false,tp:true,af:[90.1,97.5],ct:'29/12/2026 16:02 UTC−03:00',artist:'Artista',title:'Título',lps:'Classic Pan Joinville'}
const gallery=[0,1,2,3].map(i=>({id:'img'+i,kind:i?'slide':'logo',at:1798587927-i*60,pi:0xb8f3,
 format:'JPEG',width:447,height:447,pipe:0,fileId:3,version:0,size:13294,segments:2659,
 repeated:240,recovered:2656,seconds:77,speed:171,crc:'Não anunciado'}))
const rdsData={...data,gallery,spectrumLine:encoded,power:7.6,service,broadcast:{
 upper:[1,2,3].map(i=>({sync:true,blocks:2700,errors:i,trend:Array(12).fill(100),groups:{C:550}})),
 files:{logo:{size:13294,received:13290,pipe:1,fileId:6,version:0,segments:2659,missing:1,holes:[2658],cycles:2,
  previousMissing:3,repeated:24,recovered:2,seconds:96,speed:138.4,idle:17,crc:'Não anunciado',status:'Recebendo'},
  slide:{size:8000,received:6400,status:'Recebendo'}},events:[[1790000000,'Imagem recebida']],info:service,sync:true,blocks:2351,errors:7,age:.02,
 trend:[100,97,99,93,89,100,100,100,97,99,97,99],groups:{'0A':234,'2A':301},history:[[1790000000,0xb301,'rt','<b>FM</b>']]}}
let posted
const ctx={document:{getElementById:id=>nodes[id],createElement:()=>new Element()},console,
 window:{addEventListener:noop},history:{replaceState:noop},location:{hash:'#1'},Option:class{},Path2D:canvas?.Path2D||class{},
 AbortController,AbortSignal,performance,setInterval:noop,setTimeout:noop,clearTimeout:noop,
 fetch:async(url,opt)=>{
  if(opt.method==='POST')posted=JSON.parse(opt.body)
  else data.slot=Number(url.split('=')[1])
  return {ok:true,json:async()=>data}
 }}
const turn=()=>new Promise(resolve=>setImmediate(resolve))
async function test(){
 vm.runInNewContext(code,ctx)
 await turn()
 assert.equal(nodes.name.textContent,'Classic Pan')
 assert.match(nodes.dial['aria-label'],/102,2%/)
 assert.match(nodes.dial['aria-label'],/Pico estatístico · 3 s · 103,1%/)
 assert.deepEqual([...ctx.includePeaks([-20,-30,95,-60],[-10,-20,50,-80])],[-10,-20,95,-80])
 assert.match(nodes.injection['aria-label'],/RDS2 · 3 2,1%/)
 assert.equal(nodes.play0.disabled,false)
 if(canvas){
  const out=canvas.createCanvas(1872,896),g=out.getContext('2d')
  g.fillStyle='#080e18';g.fillRect(0,0,1872,896)
  for(const [id,x,y,w,h] of [['graph',0,0,732,474],['dial',748,0,540,474],['power',1304,0,568,474],
   ['times',0,490,1872,104],['meter',0,610,688,286],['injection',704,610,544,286],['confidence',1264,610,608,286]])
   g.drawImage(images[id],x,y,w,h)
  fs.writeFileSync(process.env.FM_TEST_CANVAS,out.toBuffer('image/png'))
 }
 assert.match(nodes.power['aria-label'],/\+7,8 dBr.*\+8,0 dBr/)
 assert.match(nodes.times['aria-label'],/100%.*12,4 s.*20,7%.*110%.*0,8 s/)
 nodes.times.clientWidth=350
 ctx.timeAbove({...data,analysis:null,settings:{limit:100}})
 assert.match(nodes.times['aria-label'],/Sem medição/)
 assert.equal(nodes.times.width,680)
 ctx.powerMeter({...data,analysis:{seconds:42.25,power:null,history:[]}})
 assert.match(nodes.power['aria-label'],/42 \/ 60 s/)
 ctx.confidence({...data,current:{quality:'Moderada',quality_detail:'Variação da amplitude de RF.'}})
 assert.match(nodes.confidence.title,/amplitude/)
 assert.match(nodes.confidence['aria-label'],/Moderada.*amplitude/)
 ctx.confidence(data)
 assert.equal(nodes.confidence.title,'')
 let advance,now=1000
 ctx.performance={now:()=>now}
 ctx.requestAnimationFrame=fn=>{advance=fn;return 1}
 ctx.cancelAnimationFrame=()=>{advance=null}
 const samples=Array.from({length:10},(_,i)=>[-12-i,-15,75-i,-42])
 ctx.show({...data,frames:[[25,samples]]})
 assert.match(nodes.dial['aria-label'],/100,0%/)
 now+=51;advance()
 assert.match(nodes.dial['aria-label'],/100,0%/)
 assert.match(nodes.meter['aria-label'],/12,0 dBr/)
 const tracker={},settings={trim:0,hold:3}
 const sample=(at,v)=>ctx.liveLevels([-15,-16,v,-10],settings,tracker,at)
 assert.equal(sample(0,75).current.total,100)
 const next=sample(.025,90)
 assert.equal(next.current.total,100)
 assert.equal(next.current.peak,120)
 assert(next.motion.total>100&&next.motion.total<120)
 assert.equal(sample(.49,60).current.total,100)
 assert.equal(sample(.5,65).current.total,120)
 assert.equal(sample(.7,NaN).current.total,undefined)
 assert.equal(sample(.71,60).current.total,80)
 const block={serial:41,mask:1023,injection:[9,3,null,null,null]}
 ctx.block=block
 vm.runInNewContext("player={ctx:{currentTime:10},i:0,side:true,shown:block};followSound(0,[-9,-28,72,-55],block,0);player=null",ctx)
 assert.match(nodes.dial['aria-label'],/96,0%/)
 assert.match(nodes.meter['aria-label'],/28,0 dBFS/)
 assert.match(nodes.injection['aria-label'],/Piloto 9,0%/)
 nodes.settings.onclick()
 nodes.us.value='50';nodes.power_limit.value='7.5'
 await nodes.form.onsubmit({preventDefault:noop})
 await turn()
 assert.equal(posted.settings.us,50)
 assert.equal(posted.before.us,75)
 assert.equal(posted.settings.power_limit,7.5)
 assert.equal(posted.before.power_limit,8)
 data.read_only=true;data.analysis=null;data.signal=null;data.current={quality:'Sem leitura'};data.series=[]
 nodes.graphBox.clientWidth=350
 nodes.list.children[1].onclick()
 await turn()
 assert.equal(nodes.name.textContent,'107 FM')
 assert.equal(nodes.graph.width,732)
 assert.equal(nodes.settings.disabled,true)
 assert.equal(nodes.play0.disabled,true)
 assert.doesNotMatch(nodes.dial['aria-label'],/102,2%/)
 assert.equal(nodes.content.hidden,false)
 const mc={...ctx,location:{hash:'#multicanal'},fetch:async url=>{
  assert.equal(url,'/api/modulation?slot=multi')
  return {ok:true,json:async()=>multiData}
 }}
 vm.runInNewContext(code,mc)
 await turn()
 assert.equal(nodes.content.hidden,true)
 assert.equal(nodes.multi.hidden,false)
 assert.equal(nodes.configLink.hidden,true)
 assert.equal(nodes.online.textContent,'● 3 receptores ativos')
 assert.match(nodes.watts0.textContent,/7,8 dBr/)
 assert.match(nodes.watts1.textContent,/32 \/ 60 s/)
 assert.equal(nodes.health2.textContent,'Em alerta')
 assert.equal(nodes.play3.disabled,true)
 assert.match(nodes.scope3['aria-label'],/Sem leitura/)
 assert.match(nodes.scope0['aria-label'],/RDS2 71,25 kHz 2,3%/)
 if(canvas)fs.writeFileSync(process.env.FM_TEST_CANVAS+'.multi.png',images.scope0.toBuffer('image/png'))
 nodes.scope0.clientWidth=340
 vm.runInNewContext("player={ctx:{currentTime:10},i:0,side:true,shown:block};followSound(0,[-9,-28,72,-55],block,0);player=null",mc)
 assert.match(nodes.scope0['aria-label'],/96,0%/)
 assert.equal(nodes.scope0.width,488)
 if(canvas)fs.writeFileSync(process.env.FM_TEST_CANVAS+'.phone.png',images.scope0.toBuffer('image/png'))
 mc.show({...multiData,channels:[multiData.channels[2]]})
 assert.equal(nodes.play0.title,'Ouvir Nativa')
 assert.equal(vm.runInNewContext('rows[0].slot',mc),3)
 mc.show({...multiData,channels:[]})
 assert.equal(nodes.multi.hidden,true)
 assert.equal(nodes.notice.hidden,false)
 const wc={...ctx,atob,location:{hash:'#cascata-1'},fetch:async url=>{
  assert.equal(url,'/api/modulation?slot=1&after=0')
  return {ok:true,json:async()=>waterData}
 }}
 if(canvas)wc.document={...ctx.document,createElement:t=>t==='canvas'?canvas.createCanvas(1,1):new Element()}
 nodes.spectrum.clientWidth=1280
 vm.runInNewContext(code,wc)
 await turn()
 assert.equal(nodes.analyzer.hidden,false)
 assert.equal(nodes.cards.hidden,true)
 assert.equal(nodes.play0.disabled,false)
 assert.match(nodes.probe.textContent,/19,000 kHz.*−21,0 dB/)
 assert.match(nodes.vertical['aria-label'],/−8,5 dBFS.*−10,6 dBFS/)
 if(canvas){
  const pic=canvas.createCanvas(1850,860),g=pic.getContext('2d')
  g.fillStyle='#101c2c';g.fillRect(0,0,1850,860)
  g.drawImage(images.spectrum,0,118)
  g.drawImage(images.vertical,1300,0)
  fs.writeFileSync(process.env.FM_TEST_CANVAS+'.cascade.png',pic.toBuffer('image/png'))
 }
 nodes.magnify.onchange({target:{value:'8'}})
 assert.equal(nodes.spanHz.textContent,'10 kHz')
 nodes.average.onclick();nodes.maxima.onclick()
 assert.equal(nodes.maxima['aria-pressed'],'true')
 const stats=wc.spectralStats([{points:new Uint8Array(3201).fill(200)},{points:new Uint8Array(3201).fill(100)}])
 assert.equal(stats.peak[0],200)
 assert(Math.abs(stats.avg[0]/2-100+3.01)<.02)
 nodes.freeze.onclick()
 wc.show({...waterData,cascade:{base:2,lines:[[3,Buffer.alloc(3201,120).toString('base64')]]}})
 assert.match(nodes.spectStatus.textContent,/Congelado/)
 assert.match(nodes.probe.textContent,/−21,0 dB/)
 nodes.spectrum.clientWidth=390
 nodes.freeze.onclick()
 assert.equal(nodes.spectrum.width,650)
 assert.match(nodes.probe.textContent,/−40,0 dB/)
 nodes.tune.oninput({target:{value:'2850'}})
 assert.match(nodes.probe.textContent,/71,250 kHz/)
 nodes.freeze.onclick()
 wc.show({...waterData,slot:4,signal:null,current:{quality:'Sem leitura'},lr:null,cascade:{base:0,lines:[]}})
 assert.equal(nodes.play0.disabled,true)
 assert.equal(nodes.freeze['aria-pressed'],'false')
 assert.equal(nodes.spectStatus.textContent,'Sem leitura')
 assert.doesNotMatch(nodes.probe.textContent,/−40,0/)
 const sc={...ctx,atob,location:{hash:'#estereo-1'},fetch:async url=>{
  assert.equal(url,'/api/modulation?slot=1&stereo=0')
  return {ok:true,json:async()=>stereoData}
 }}
 vm.runInNewContext(code,sc)
 await turn()
 assert.equal(nodes.stereoView.hidden,false)
 assert.equal(nodes.analyzer.hidden,true)
 assert.equal(nodes.cards.hidden,true)
 assert.equal(nodes.play0.disabled,false)
 assert.match(nodes.phase['aria-label'],/Correlação \+0,85/)
 assert.match(nodes.waves['aria-label'],/1,2 dB L.*−0,4 dB/)
 assert.equal(nodes.stGrade0.hidden,true)
 assert.equal(nodes.stGrade1.hidden,true)
 assert.equal(nodes.stGrade2.textContent,'Bom')
 assert.equal(nodes.stGrade3.textContent,'Excelente')
 assert.equal(nodes.stPointer2.style.left,'40%')
 assert.equal(nodes.stValue2.textContent,'1,2 dB L')
 assert.equal(nodes.stValue3.textContent,'−0,4 dB')
 assert.equal(nodes.stFill0.hidden,false)
 assert.equal(nodes.stFill3.hidden,true)
 assert.match(nodes.stereoSubs['aria-label'],/RDS2.*71,25/)
 assert.match(nodes.stereoPlot['aria-label'],/Espectro MPX/)
 if(canvas){
  const out=canvas.createCanvas(1848,860),g=out.getContext('2d')
  g.fillStyle='#080e18';g.fillRect(0,0,1848,860)
  for(const [id,x,y] of [['phase',0,0],['waves',823,0],['stereoPlot',823,403],['stereoSubs',823,786]])
   g.drawImage(images[id],x,y)
  fs.writeFileSync(process.env.FM_TEST_CANVAS+'.stereo.png',out.toBuffer('image/png'))
 }
 nodes.seePhase.onclick()
 assert.match(nodes.stereoPlot['aria-label'],/60 segundos/)
 assert.equal(nodes.seeMPX['aria-pressed'],'false')
 vm.runInNewContext("player={ctx:{currentTime:10},i:0,side:true,shown:block};followSound(0,[-9,-28,72,-55],block,0);player=null",sc)
 assert.equal(vm.runInNewContext('shownStereo.serial',sc),41)
 sc.show({...stereoData,stereo:{last:5250000,rows:[{id:5250000,serial:42,locked:false}]}})
 assert.match(nodes.phase['aria-label'],/Sem sincronismo/)
 assert.doesNotMatch(nodes.phase['aria-label'],/0,85/)
 for(let i=0;i<4;i++){
  assert(nodes['stPointer'+i].hidden)
  assert.equal(nodes['stValue'+i].textContent,'—')
  assert(nodes['stGrade'+i].hidden)
 }
 const meter=(n,balance,mono)=>sc.stereoMeters({...phaseRow,id:n*250000,balance,mono,peaks:[0,0,-2.9,-34.4]})
 meter(1,0,0)
 assert.equal(nodes.stValue2.textContent,'Centro')
 assert.equal(nodes.stValue1.textContent,'−34,4 dBFS')
 assert.equal(nodes.stPointer2.style.left,'50%')
 assert.equal(nodes.stPointer3.style.left,'100%')
 assert.equal(nodes.stGrade3.textContent,'Excelente')
 for(const n of [2,2,2,3])meter(n,4,-9)
 assert.equal(nodes.stGrade2.textContent,'Excelente')
 assert.equal(nodes.stGrade3.textContent,'Excelente')
 meter(4,4,-9)
 assert.equal(nodes.stGrade2.textContent,'Ruim')
 assert.equal(nodes.stGrade3.textContent,'Ruim')
 meter(5,-10,-18)
 assert.equal(nodes.stPointer2.style.left,'0%')
 assert.equal(nodes.stPointer3.style.left,'0%')
 assert.equal(nodes.stValue2.textContent,'10,0 dB L')
 assert.equal(nodes.stValue3.textContent,'−18,0 dB')
 meter(6,null,null)
 assert.equal(nodes.stGrade2.hidden,true)
 assert.equal(nodes.stPointer3.hidden,true)
 assert.equal(nodes.stValue2.textContent,'—')
 for(const [b,m,grade] of [[.5,-1.5,'Excelente'],[1.5,-3,'Bom'],[-3,-6,'Moderado'],[3.1,-6.1,'Ruim']]){
  sc.clearStereo()
  meter(1,b,m)
  assert.equal(nodes.stGrade2.textContent,grade)
  assert.equal(nodes.stGrade3.textContent,grade)
 }
 assert.equal(nodes.stValue2.textContent,'3,1 dB R')
 sc.show({...stereoData,stereo:null,slot:4,signal:null,current:{quality:'Sem leitura'},spectrum:null})
 assert.equal(nodes.play0.disabled,true)
 assert.equal(vm.runInNewContext('stereoRows.length',sc),0)
 assert.match(nodes.phase['aria-label'],/Sem leitura/)
 const rd={...ctx,atob,location:{hash:'#rds-1'},fetch:async url=>{
  assert.equal(url,'/api/modulation?slot=1&rds=1')
  return {ok:true,json:async()=>rdsData}
 }}
 nodes.rHistory.hidden=true
 vm.runInNewContext(code,rd)
 await turn()
 assert.equal(nodes.rdsView.hidden,false)
 assert.equal(nodes.rRT.textContent.length,64)
 assert.equal(nodes.rPS.textContent,'CLASSICP')
 assert.match(nodes.rQuality['aria-label'],/99,70%/)
 assert.equal(nodes.play0.disabled,false)
 if(canvas)fs.writeFileSync(process.env.FM_TEST_CANVAS+'.rds.png',images.rQuality.toBuffer('image/png'))
 nodes.rUpper.onclick()
 assert.equal(nodes.rUpperPage.hidden,false)
 assert.equal(nodes.gCount.textContent,'4 de 4')
 nodes.gTile0.onclick()
 assert(nodes.rViewer.open)
 assert.match(nodes.gStation.textContent,/Classic Pan · 88,3 MHz · PI B8F3/)
 assert.match(nodes.gName.textContent,/Logotipo/)
 assert.equal(nodes.gStamp.textContent,'29/12/2026  ·  20:45:27')
 nodes.rViewer.onkeydown({key:'ArrowLeft',preventDefault:noop})
 assert.equal(nodes.gPos.textContent,'4 de 4')
 assert.match(nodes.gName.textContent,/Apresentação/)
 rd.show({...rdsData,gallery:[{...gallery[0],id:'next'},...gallery.slice(0,3)]})
 assert(nodes.rViewer.open)
 assert.equal(nodes.gPos.textContent,'Fora da galeria')
 nodes.gNext.onclick()
 assert.equal(nodes.gPos.textContent,'1 de 4')
 nodes.gMini1.onclick()
 assert.equal(nodes.gPos.textContent,'2 de 4')
 nodes.gClose.onclick()
 assert(!nodes.rViewer.open)
 rd.show({...rdsData,gallery:[],galleryError:true})
 assert.match(nodes.gMessage.textContent,/armazenamento/)
 rd.show(rdsData)
 assert.equal(nodes.rHero.hidden,true)
 assert.match(nodes.upperLock.textContent,/3 de 3/)
 assert.equal(nodes.slidePct.textContent,'80%')
 assert.equal(nodes.logoPct.textContent,'99%')
 assert.equal(nodes.logoBrief.textContent,'Faltam 4 bytes')
 assert.equal(nodes.logoBytes.textContent,'13.290 de 13.294 bytes')
 assert.equal(nodes.logoHoles.textContent,'2658')
 assert.equal(nodes.logoIdentity.textContent,'1 · 6 · 0')
 assert.equal(nodes.logoRecovered.textContent,'2')
 assert.equal(nodes.logoLost.textContent,'3')
 assert.equal(nodes.logoCheck.textContent,'Não anunciado')
 assert.equal(nodes.logoIdle.textContent,'Há 0 min 17 s')
 assert.match(nodes.uQuality['aria-label'],/99,89%/)
 assert.equal(nodes.play0.disabled,false)
 if(canvas)for(const k of ['uQuality','uSpectrum'])fs.writeFileSync(process.env.FM_TEST_CANVAS+'.'+k+'.png',images[k].toBuffer('image/png'))
 rd.show({...rdsData,broadcast:{...rdsData.broadcast,files:{logo:{status:'Recebido',size:10,received:10,image:{id:'abc',format:'PNG',width:1,height:1}}}}})
 assert.equal(nodes.logoImage.src,'/api/rds2?slot=1&id=abc')
 rd.show({...rdsData,signal:null,broadcast:null})
 assert.equal(nodes.logoImage.src,undefined)
 assert.equal(nodes.upperLock.textContent,'Sem sinal')
 assert.equal(nodes.gCount.textContent,'4 de 4')
 nodes.gTile1.onclick()
 assert(nodes.rViewer.open)
 rd.show(rdsData)
 nodes.rPast.onclick()
 assert.equal(nodes.rUpperPage.hidden,true)
 assert(!nodes.rViewer.open)
 assert.equal(nodes.rHistory.hidden,false)
 nodes.rData.onclick()
 rd.show({...rdsData,service:{},broadcast:{sync:false,info:{},blocks:0}})
 assert.equal(nodes.rRT.textContent,'—')
 assert.match(nodes.rLock.textContent,/Buscando/)
 rd.show({...rdsData,slot:4,signal:null,service:{},broadcast:null})
 assert.equal(nodes.play0.disabled,true)
 assert.equal(nodes.rPS.textContent,'—')
 assert.equal(nodes.rLock.textContent,'Sem leitura')
 rd.serviceSummary({...rdsData,slot:4})
 assert.equal(nodes.rdsBar.href,'#rds-4')
 console.log('RDS OK · texto completo, sincronismo, perda de sinal e histórico')
 console.log('Estéreo OK · fase, réguas, estabilidade, limites, escuta e perda de sincronismo')
 console.log('Cascata OK · cursor, zoom, média linear, pico, congelamento e troca de emissora')
 console.log('Multicanal OK · falha isolada, escuta, tela estreita e escopo')
 console.log('Modulação OK · gráfico, VUs, ajustes, troca de canal e falta de sinal')
}
test().catch(err=>{console.error(err);process.exitCode=1})

// A mesma página, com sessão e resposta de teste, no Chrome da bancada.
function browserCheck(){
 const {spawnSync,execFileSync}=require('node:child_process')
 const chrome=['google-chrome','chromium'].find(file=>spawnSync(file,['--version']).status===0)
 if(!chrome)return
 const dir=fs.mkdtempSync(require('node:os').tmpdir()+'/modulation-')
 try{
  const file=dir+'/mod.html'
  const account=fs.readFileSync('admin.html','utf8').split('<template id="account">')[1].split('</template>')[0]
   .replaceAll('@USER@','fm').replace('@PAGE@','demo').replace('@IDLE@','900000')
  const mock='<script>window.fetch=async()=>({ok:true,status:200,headers:new Headers(),json:async()=>('+JSON.stringify(data)+')});'+
   'setTimeout(()=>{const el=id=>document.getElementById(id);el("settings").click();'+
   'document.body.dataset.ready=String(el("edit").open&&!el("content").hidden&&el("play0").disabled===false&&'+
   'el("power").getAttribute("aria-label").includes("7,8 dBr")&&el("times").getAttribute("aria-label").includes("12,4 s")&&el("dial").getAttribute("aria-label").includes("102,2%")&&document.documentElement.scrollWidth<=innerWidth+1)},350)</script>'
  const doc=page.split('<script>')[0].replace('</header>',()=>account+'</header>')+mock+'<script>'+code+'</script></body></html>'
  fs.writeFileSync(file,doc)
  const checkGrid='<script>window.fetch=async()=>({ok:true,status:200,headers:new Headers(),json:async()=>('+JSON.stringify(multiData)+')});'+
   'setTimeout(()=>{const el=id=>document.getElementById(id);const cards=document.querySelectorAll("#multiGrid article");'+
   'document.body.dataset.ready=String(cards.length===4&&!el("multi").hidden&&el("play3").disabled&&!el("play1").disabled&&'+
   'el("scope0").getAttribute("aria-label").includes("102,2%")&&document.documentElement.scrollWidth<=innerWidth+1&&'+
   '(innerWidth<1800||cards[3].getBoundingClientRect().bottom<=1080))},350)</script>'
  fs.writeFileSync(dir+'/multi.html',doc.replace(mock,()=>checkGrid))
  const checkWater='<script>window.fetch=async()=>({ok:true,status:200,headers:new Headers(),json:async()=>('+JSON.stringify(waterData)+')});'+
   'setTimeout(()=>{const el=id=>document.getElementById(id);el("freeze").click();el("average").click();el("maxima").click();'+
   'document.body.dataset.ready=String(!el("analyzer").hidden&&!el("play0").disabled&&el("probe").textContent.includes("−21,0 dB")&&'+
   'el("spectStatus").textContent.includes("Congelado")&&document.documentElement.scrollWidth<=innerWidth+1)},350)</script>'
  fs.writeFileSync(dir+'/water.html',doc.replace(mock,()=>checkWater))
  const checkPhase='<script>window.fetch=async()=>({ok:true,status:200,headers:new Headers(),json:async()=>('+JSON.stringify(stereoData)+')});'+
   'setTimeout(()=>{const el=id=>document.getElementById(id);el("seePhase").click();'+
   'document.body.dataset.ready=String(!el("stereoView").hidden&&!el("play0").disabled&&el("phase").getAttribute("aria-label").includes("+0,85")&&'+
   'el("stGrade2").textContent==="Bom"&&el("stGrade3").textContent==="Excelente"&&el("stPointer3").offsetWidth>0&&'+
   'Array.from(document.querySelectorAll(".stereoReading")).every(r=>r.scrollWidth<=r.clientWidth+1)&&'+
   'el("stereoPlot").getAttribute("aria-label").includes("60 segundos")&&document.documentElement.scrollWidth<=innerWidth+1&&'+
   '(innerWidth<1800||el("stereoSubs").getBoundingClientRect().bottom<=1080))},350)</script>'
  fs.writeFileSync(dir+'/stereo.html',doc.replace(mock,()=>checkPhase))
  const checkRDS='<script>window.fetch=async()=>({ok:true,status:200,headers:new Headers(),json:async()=>('+JSON.stringify(rdsData).replaceAll('<','\\u003c')+')});'+
   'setTimeout(()=>{const el=id=>document.getElementById(id);el("rUpper").click();'+
   'el("gTile0").click();const shown=el("rViewer").open&&el("gStats").textContent.includes("13.294 bytes")&&el("rViewer").scrollWidth<=el("rViewer").clientWidth+1;'+
   'el("gNext").click();const moved=el("gPos").textContent==="2 de 4";el("gClose").click();'+
   'el("logoDetails").open=true;const upper=shown&&moved&&!el("rViewer").open&&el("logoBrief").textContent==="Faltam 4 bytes"&&!el("rUpperPage").hidden&&el("slidePct").textContent==="80%"&&document.documentElement.scrollWidth<=innerWidth+1;el("rPast").click();'+
   'const safe=!el("rEntries").querySelector("img")&&el("rEntries").textContent.includes("<b>FM</b>");el("rData").click();'+
   'document.body.dataset.ready=String(upper&&safe&&!el("rdsView").hidden&&!el("play0").disabled&&el("rRT").textContent.length===64&&'+
   'el("rQuality").getAttribute("aria-label").includes("99,70%")&&document.documentElement.scrollWidth<=innerWidth+1)},350)</script>'
  fs.writeFileSync(dir+'/rds.html',doc.replace(mock,()=>checkRDS))
  for(const size of ['1920,1080','520,840'])for(const multi of [false,true,'water','stereo','rds']){
   const url='file://'+(multi==='rds'?dir+'/rds.html#rds-1':multi==='stereo'?dir+'/stereo.html#estereo-1':multi==='water'?dir+'/water.html#cascata-1':multi?dir+'/multi.html#multicanal':file)
   const out=execFileSync(chrome,['--headless','--disable-gpu','--no-first-run','--user-data-dir='+dir+'/profile',
    '--window-size='+size,'--virtual-time-budget=800','--dump-dom',url],{encoding:'utf8',timeout:25000,stdio:['ignore','pipe','pipe']})
   assert(out.includes('data-ready="true"'),url+' '+size+' '+out.match(/<body[^>]*>/)?.[0])
   console.log('Chrome OK · '+(multi==='rds'?'RDS':multi==='stereo'?'Estéreo':multi==='water'?'Cascata':multi?'Multicanal':'Modulação')+' · '+size)
  }
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}
browserCheck()
