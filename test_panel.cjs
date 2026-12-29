// Exercita lógica e eventos de formulário em um DOM mínimo, sem browser.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm')
const html=fs.readFileSync('painel.html','utf8')
assert.doesNotMatch(html,/raspberry/i)
class Element {
 constructor(){this.style={};this.value='';this.textContent='';this.dataset={};this.children=[]}
 set innerHTML(h){this.html=h;for(const m of h.matchAll(/id="([^"]+)"/g))elements[m[1]]=new Element()}
 reportValidity(){return +this.value>=1&&+this.value<=300}
 replaceChildren(){this.children=[]}
 append(e){this.children.push(e)}
 scrollIntoView(){}
}
const elements={}
const document={documentElement:{dataset:{api:'off'}},getElementById:id=>elements[id],createElement:()=>new Element()}
new Element().innerHTML=html.split('<script>')[0]
let saved,frame
const context={document,localStorage:{setItem:(key,val)=>saved=val,getItem:()=>null},setInterval:fn=>frame=fn}
vm.runInNewContext(html.split('<script>')[1].split('</script>')[0],context)
const e=elements
assert.equal(Object.keys(e).filter(k=>k.endsWith('limit')).length,8)
assert.equal(Object.keys(e).filter(k=>k.endsWith('time')).length,8)
e.scene0.value='silence'
for(let i=0;i<39;i++)frame()
assert.equal(e.state0.textContent,'Em contagem')
frame()
assert.equal(e.state0.textContent,'Alerta')
assert.equal(e.state1.textContent,'Normal')
assert.match(e.feed.children[0].textContent,/silêncio/)
e.scene0.value='ok'
for(let i=0;i<8;i++)frame()
assert.equal(e.state0.textContent,'Normal')
e['1audiotime'].value='1'; e['1audiotime'].oninput()
e['1audiolimit'].value='-38'; e['1audiolimit'].oninput()
e.save.onclick().then(()=>{
 assert.equal(JSON.parse(saved)[1].limits.audio,-38)
 assert.equal(JSON.parse(saved)[0].limits.audio,-35)
 e.scene1.value='low'
 for(let i=0;i<4;i++)frame()
 assert.equal(e.state1.textContent,'Alerta')
 assert.equal(e.status,undefined)
 assert.match(e.feed.children[0].textContent,/Jovem Pan/)
 e.scene1.value='usb';frame()
 assert.equal(e.state1.textContent,'Falha no receptor')
 console.log('Painel OK · DOM simulado')
})

async function thermalTest(){
 const t=Date.UTC(2026,11,22,4,0)/1000
 const cpu={id:'cpu',label:'CPU',current:70400,peak:73000,at:t-10,trips:{passive:85000,hot:95000}}
 const ddr={id:'ddr',label:'DDR',current:null,peak:null,at:null,trips:{}}
 const summary={ts:t,saved:true,sensors:[cpu,ddr]}
 context.temperatures(summary)
 assert.match(e.temps.html,/70,4 °C/)
 assert.match(e.temps.html,/73,0 °C/)
 assert.match(context.sensorCard({...cpu,current:85000}),/Limite passivo atingido/)
 assert.match(context.sensorCard({...cpu,current:95000}),/sensor danger/)
 context.temperatures(null)
 assert.match(e.temps.html,/indisponível/)
 console.log('Sensores OK')
}
thermalTest().catch(err=>{console.error(err);process.exitCode=1})

async function adminTest(path){
 const template=fs.readFileSync('admin.html','utf8')
 const registry={}, calls=[], reads=[]
 class Node {
  constructor(){this.children=[];this.textContent=''}
  set innerHTML(t){this.html=t;for(const m of t.matchAll(/id="([^"]+)"/g))registry[m[1]]=new Node()}
  setAttribute(k,v){this[k]=v}
  add(e){this.append(e)}
  append(e){this.children.push(e)}
  get childElementCount(){return this.children.length}
  replaceChildren(){this.children=[]}
  focus(){}
 }
 new Node().innerHTML=template.split('<script>')[0]
 const doc={getElementById:id=>registry[id],createElement:()=>new Node()}
 const ports=Array.from({length:4},(_,i)=>({port:'123456789abc:'+(i+1),path:'1-'+(i+1)}))
 const rows=JSON.parse(fs.readFileSync('presets.json')).map((r,i)=>({...r,enabled:true,port:ports[i].port,agc:false,ppm:0,window:1}))
 rows[0].name='<img src=x>'
 const state={indicator:{label:'Ethernet OK - RF indisponível',level:'bad'},rows,box:{ready:true,version:'0.3.0-alpha.3',update_tag:'v0.3.0'},channels:[{m:{rf:-24,rds:-38,rds_raw:-120,rds_floor:-55,clip:0},at:'agora'},{error:'USB'}]}
 state.channels.push({}, {})
 const bot={enabled:true,owner:'123',chat:'123',configured:true}
 const bots=[bot,...[2,3,4].map(bot_id=>({bot_id,enabled:false,configured:false,owner:'',chat:'',stations:[]}))]
 const u={version:state.box.version,latest:'v0.3.0',base:state.box.version,versions:['0.6.0','0.5.0','0.4.7'],notes:'<img src=x>',available:true,history:[{ts:10,message:'OK',version:'X'}]}
 const storage={capacity:32000000000,total:31000000000,used:15500000000,available:14200000000,boot:true}
 const replies={'/state':state,'/settings/hdmi':{active:'inactive',startup:'disabled',loaded:'loaded',ports:['card1-HDMI-A-1']},'/settings/storage':{storage},'/settings':{rows,ports,gains:[14.4,16.6],windows:[.25,1],bot,bots,viewers:[]},'/receivers':{retuned:[1]},'/telegram':bot,'/updates':u}
 replies['/settings'].recordings=rows.map(r=>({station:[r.name,r.mhz],enabled:false,telegram:false,
  types:['audio','silence'],days:30,mb:256,before:15,after:15}))
 const ctx={location:{pathname:path},document:doc,AbortSignal,window:{addEventListener(){}},Option:class{},
  setTimeout(){},clearTimeout(){},confirm:()=>true,fetch:async(url,opts)=>{
   reads.push(url)
   if(opts.body){assert.equal(opts.headers['X-FM-Panel'],'1');calls.push([url,JSON.parse(opts.body)])}
   return {ok:true,json:async()=>structuredClone(replies[url]||{})}
  }}
 await vm.runInNewContext(template.split('<script>')[1].split('</script>')[0],ctx)
 await new Promise(resolve=>setImmediate(resolve))
 const ui=registry
 assert.equal(ui.fatal.textContent,'')
 assert.equal(ui.mode.textContent,state.indicator.label)
 assert.equal(ui.mode.className,'badge bad')
 assert.equal(ui.releaseTag.textContent,'v0.3.0')
 assert.equal(ui.releaseNotice.hidden,false)
 if(path==='/configuracoes')assert.equal(ui.releaseLink.hidden,false)
 if(path==='/configuracoes'){
  assert.equal(ui.clipSetup.hidden,false)
  assert.equal(ui.recTitle0.textContent,rows[0].name+' · '+String(rows[0].mhz).replace('.',',')+' MHz')
  assert.equal(ui.recOptions3.disabled,true)
  ui.recOn3.checked=true;ui.recOn3.onchange()
  assert.equal(ui.recOptions3.disabled,false)
  ui.rec3rf.checked=ui.recSend3.checked=true
  ui.after3.value=25
  await ui.clipForm.onsubmit({preventDefault(){}})
  const [route,rules]=calls.pop()
  assert.equal(route,'/settings/recordings')
  assert.equal(rules[3].after,25)
  assert.equal(rules[3].telegram,true)
  assert.equal(rules[0].enabled,false)
  assert.deepEqual(rules[3].types,['audio','silence','rf'])
  assert.equal(ui.hdmiSteps.hidden,false)
  assert.match(ui.hdmiDetail.textContent,/card1-HDMI-A-1/)
  Object.assign(replies['/settings/hdmi'],{active:'active',startup:'enabled',rendering:true,control:true,
   monitors:[{port:'HDMI-A-1',name:'Pi',modes:['1920x1080']},{port:'HDMI-A-2',modes:['1280x720']}],port:'HDMI-A-1',mode:'1920x1080'})
  await ui.checkHDMI.onclick()
  assert.equal(ui.hdmiSteps.hidden,true)
  assert.match(ui.hdmiReport.textContent,/recebendo dados/)
  assert.equal(ui.hdmiFields.disabled,false)
  assert.equal(ui.hdmiMode.value,'1920x1080')
  ui.hdmiPort.value='HDMI-A-2';ui.hdmiPort.onchange()
  assert.equal(ui.hdmiMode.value,'auto')
  ui.hdmiMode.value='1280x720';ui.hdmiMode.onchange()
  await ui.checkHDMI.onclick()
  assert.equal(ui.hdmiMode.value,'1280x720')
  await ui.hdmiForm.onsubmit({preventDefault(){}})
  assert.deepEqual(calls.pop(),['/settings/hdmi',{enabled:true,port:'HDMI-A-2',mode:'1280x720'}])
  ui.hdmiOn.checked=false;ui.hdmiOn.onchange()
  await ui.hdmiForm.onsubmit({preventDefault(){}})
  assert.deepEqual(calls.pop(),['/settings/hdmi',{enabled:false,port:'',mode:''}])
  assert.equal(ui.cardCapacity.textContent,'32,00 GB')
  assert.equal(ui.cardTotal.textContent,'31,00 GB')
  assert.equal(ui.cardUsed.textContent,'15,50 GB')
  assert.equal(ui.cardAvailable.textContent,'14,20 GB')
  assert.equal(ui.cardMeter.value,50)
  assert.equal(ui.cardPercent.textContent,'50,0% em uso')
  assert.match(ui.cardHint.textContent,/inicialização/)
  await ctx.poll()
  assert.equal(reads.filter(url=>url==='/settings/storage').length,1)
  replies['/settings/storage']={storage:null}
  await ctx.readCard()
  assert(ui.cardDetails.hidden)
  assert.match(ui.cardHint.textContent,/indisponível/)
  assert(!ui.receivers.html.includes('<img'))
  assert.equal(ui.station0.textContent,rows[0].name)
  assert.match(ui.raw0.textContent,/75/);assert.match(ui.avg0.textContent,/38/)
  assert.match(ui.usbtotal.textContent,/4 de 4/)
  ui.port3.value=ui.port0.value
  ui.port3.onchange()
  assert.equal(ui.dev3.textContent,'Porta repetida')
  await ui.radioForm.onsubmit({preventDefault(){}})
  assert.equal(calls.length,0)
  ui.port3.value=''
  await ui.radioForm.onsubmit({preventDefault(){}})
  assert.equal(calls.length,0)
  ui.port3.value=ports[3].port
  ui.use2.checked=false
  ui.use2.onchange()
  await ui.scan.onclick()
  assert.equal(ui.port3.value,ports[3].port)
  assert.equal(ui.stats2.hidden,true)
  ui.agc0.checked=true;ui.agc0.onchange()
  assert(ui.gain0.disabled)
  ui.mhz0.value='88,75';ui.ppm0.value='-3'
  ui.mhz0.oninput()
  assert(!ui.swap0.hidden&&ui.swap1.hidden&&!ui.opt0b1.hidden&&ui.opt0b2.hidden)
  ui.keep0b1.checked=false
  ui.reset0.value='reset';ui.reset0.onchange()
  assert(!ui.default0.hidden)
  await ui.radioForm.onsubmit({preventDefault(){}})
  assert.deepEqual(calls[0][1].choices,{'1':{before:[rows[0].name,88.3],reset:true,linked:[1],remove:[1]}})
  assert.equal(calls[0][1].rows[0].mhz,88.75)
  assert.equal(calls[0][1].rows[0].agc,true)
  assert.equal(calls[0][1].rows[1].agc,false)
  assert.equal(calls[0][1].rows[2].enabled,false)
  assert.equal(calls[0][1].rows[3].port,ports[3].port)
  assert.equal(ui.dailyTime.disabled,true)
  assert.equal(ui.dailyTime.value,'08:00')
  ui.dailyEnabled.checked=true
  ui.botForm.oninput()
  assert.equal(ui.dailyTime.disabled,false)
  ui.dailyTime.value='17:45'
  ui.botForm.oninput()
  assert.match(ui.dailyHint.textContent,/17:45.*privado/)
  assert(ui.alerts_group.disabled&&ui.reports_group.disabled)
  ui.chat.value='-100123'
  ui.botForm.oninput()
  assert(!ui.alerts_group.disabled&&!ui.reports_group.disabled)
  assert.match(ui.dailyHint.textContent,/privado/)
  ui.alerts_group.checked=ui.reports_group.checked=true
  ui.botForm.oninput()
  assert.match(ui.dailyHint.textContent,/privado e no grupo/)
  replies['/telegram']={...bot,daily_enabled:true,daily_time:'17:45',chat:'-100123',routes:{alerts:['private','group'],reports:['private','group']}}
  ui.token.value='sample'
  await ui.botForm.onsubmit({preventDefault(){}})
  assert.equal(calls[1][0],'/telegram');assert.equal(ui.token.value,'')
  assert.deepEqual(calls[1][1].routes,replies['/telegram'].routes)
  assert.equal(calls[1][1].daily_enabled,true)
  assert.equal(calls[1][1].daily_time,'17:45')
  assert.equal(ui.dailyEnabled.checked,true)
  assert.equal(ui.dailyTime.value,'17:45')
  replies['/telegram/test']={tests:{private:true,group:false}}
  await ui.testBot.onclick();assert.equal(calls[2][0],'/telegram/test')
  assert.match(ui.botMsg.textContent,/Privado · enviado.*Grupo · falha/)
  assert(ui.alerts_private.checked&&ui.reports_group.checked)
  const submit=()=>ui.accessForm.onsubmit({preventDefault(){}})
  assert.equal(ui.access.hidden,false)
  replies['/viewers']={viewers:['plantao']}
  ui.viewerName.value='plantao'
  ui.viewerPassword.value='4'
  ui.reveal.onclick()
  await submit()
  assert.deepEqual(calls[3],['/viewers',{action:'create',name:'plantao',password:'4'}])
  assert.equal(ui.viewerPassword.value,'')
  assert.equal(ui.viewerPassword.type,'password')
  assert.equal(ui.accessCount.textContent,'1 conta')
  ui.viewerList.children[0].children[1].onclick()
  assert(ui.viewerName.readOnly)
  ui.viewerPassword.value='rádio: a'
  await submit()
  assert.deepEqual(calls[4],['/viewers',{action:'reset',name:'plantao',password:'rádio: a'}])
  replies['/viewers']={viewers:[]}
  await ui.viewerList.children[0].children[2].onclick()
  assert.deepEqual(calls[5],['/viewers',{action:'remove',name:'plantao'}])
  assert.equal(ui.viewerList.children.length,0)
  assert.equal(ui.viewerName.readOnly,false)
  assert.equal(calls[1][1].bot_id,1)
  assert.deepEqual(calls[1][1].stations,[1,2,3,4])
  assert.equal(ui.tgName1.textContent,rows[0].name)
  assert.match(ui.tgInfo1.textContent,/88,75 MHz/)
  assert.match(ui.tgInfo3.textContent,/Inativo/)
  ui.pickBot3.onclick()
  assert.equal(ui.owner.value,'')
  assert.equal(ui.enabled.checked,false)
  assert.equal(ui.tgStation1.checked,false)
  ui.enabled.checked=true;ui.owner.value='789';ui.token.value='sample'
  ui.botForm.oninput()
  await ui.botForm.onsubmit({preventDefault(){}})
  assert.match(ui.botMsg.textContent,/pelo menos uma emissora/)
  assert.equal(calls.length,6)
  assert.equal(ui.typeFilters.hidden,true)
  assert(ui.tgType2audio.checked&&ui.tgType2silence.checked)
  ui.tgStation2.checked=ui.tgStation4.checked=true
  ui.tgType2audio.checked=false
  ui.tgType4rf.checked=false
  ui.botForm.oninput()
  assert(!ui.typeRow2.hidden&&ui.typeRow1.hidden)
  const types=JSON.parse(JSON.stringify(ctx.selectedTypes()))
  replies['/telegram']={...bot,bot_id:4,owner:'789',chat:'789',stations:[2,4],alert_types:types}
  await ui.botForm.onsubmit({preventDefault(){}})
  assert.deepEqual(calls[6][1].stations,[2,4])
  assert.equal(calls[6][1].bot_id,4)
  assert(!calls[6][1].alert_types[2].includes('audio')&&calls[6][1].alert_types[2].includes('silence'))
  assert(!calls[6][1].alert_types[4].includes('rf')&&calls[6][1].alert_types[4].includes('audio'))
  assert.equal(ui.token.value,'')
  await ui.testBot.onclick()
  assert.deepEqual(calls[7],['/telegram/test',{bot_id:4}])
  ui.pickBot0.onclick()
  assert(ui.tgType2audio.checked&&ui.tgType4rf.checked)
  assert.equal(ui.owner.value,'123')
  assert.equal(ui.dailyTime.value,'17:45')
  ui.pickBot3.onclick()
  assert(!ui.tgType2audio.checked&&!ui.tgType4rf.checked)
  assert.equal(ui.owner.value,'789')
  assert(!ui.tgStation1.checked&&ui.tgStation2.checked&&!ui.tgStation3.checked&&ui.tgStation4.checked)
  vm.runInNewContext("config.viewer_scopes={plantao:null};config.panels={available:true,pending:1,devices:[]};bots[3].routes={alerts:['private']};setupPanels();initAccess(['plantao'])",ctx)
  assert.equal(ui.remotePanels.hidden,false)
  assert.equal(ui.panelChoices.children.length,4)
  ui.pairCode.value='abc123de'
  ui.pairName.value='Opec'
  const first=ui.panelChoices.children[1]
  first.children[0].children[0].checked=true
  first.children[0].children[0].onchange()
  const options=first.children[1].children
  options[options.length-1].children[0].checked=true
  const scope=[JSON.parse(JSON.stringify(vm.runInNewContext('stationRefs()[1]',ctx)))]
  const d={id:'panel',status:'online',name:'Opec',scope,alerts:{2:[4]},stats:{cpu:7,ip:'192.168.1.40'}}
  replies['/settings/panels']={available:true,pending:0,devices:[d]}
  await ui.remoteForm.onsubmit({preventDefault(){}})
  assert.deepEqual(calls.at(-1),['/settings/panels',{action:'pair',code:'ABC123DE',name:'Opec',scope,alerts:{2:[4]}}])
  ui.pairedList.children[0].children[1].onclick()
  assert.equal(ui.pairCode.disabled,true)
  ui.pairName.value='Comercial'
  await ui.remoteForm.onsubmit({preventDefault(){}})
  assert.deepEqual(calls.at(-1)[1],{action:'edit',id:'panel',name:'Comercial',scope,alerts:{2:[4]}})
  ui.viewerList.children[0].children[1].onclick()
  assert.equal(ui.viewerPassword.disabled,true)
  for(const i of [1,3,4])ui.viewerScope.children[i].children[0].checked=false
  replies['/viewers']={viewers:['plantao']}
  await submit()
  assert.deepEqual(calls.at(-1)[1],{action:'access',name:'plantao',scope})
  assert.equal(ui.viewerPassword.disabled,false)
 }else{
  assert(!reads.includes('/settings/storage'))
  assert.equal(ui.cardCapacity.textContent,'')
  assert.equal(ui.notes.textContent,u.notes);assert.equal(ui.history.children.length,1)
  assert.equal(ui.install.disabled,false);assert.equal(ui.rollback.disabled,false)
  await ui.install.onclick();assert.deepEqual(calls[0],['/update/install',{version:u.latest}])
  ui.restoreVersion.value='0.4.7';ui.restoreVersion.onchange()
  assert.match(ui.restoreWarning.textContent,/cascata/)
  ui.restoreVersion.value='0.6.0';ui.restoreVersion.onchange()
  assert.match(ui.restoreWarning.textContent,/decodificador RDS/)
  ui.restoreVersion.value='0.5.0';ui.restoreVersion.onchange()
  ctx.updates(u,state)
  assert.equal(ui.restoreVersion.value,'0.5.0')
  assert.match(ui.restoreWarning.textContent,/analisador estéreo/)
  await ui.rollback.onclick()
  assert.deepEqual(calls.at(-1),['/update/rollback',{from:u.version,version:'0.5.0'}])
  ctx.updates({...u,version:'0.5.0',versions:['0.4.7','0.6.0']},state)
  assert.equal(ui.restoreVersion.value,u.version);assert(ui.install.disabled)
  ctx.updates({...u,versions:[]},state)
  assert(ui.rollback.disabled);assert(ui.restoreVersion.disabled)
  ctx.updates({...u,version:'0.3.0',base:'0.3.0',available:false},state)
  assert.equal(ui.phase.textContent,'Atualizado');assert(ui.install.disabled)
  assert.equal(ui.releaseNotice.hidden,true)
  ctx.updates({...u,latest:null,available:false,message:'HTTP 404.'},state)
  assert.match(ui.operation.textContent,/404/);assert.equal(ui.github,undefined)
  assert.equal(ui.phase.textContent,'Confira o aviso')
  ctx.updates({...u,busy:true},state)
  assert(ui.install.disabled&&ui.check.disabled&&ui.rollback.disabled)
 }
 console.log('Administração OK · DOM simulado · '+path)
}
adminTest('/configuracoes').then(()=>adminTest('/atualizacoes'))
require('./test_display.cjs')
require('./test_login.cjs')
require('./test_archive.cjs')
require('./test_modulation.cjs')

// Navegador real com API local simulada. Valida o campo de horário nativo,
// o envio da configuração e a restauração do estado sem preencher o token.
function scheduleChrome(){
 const {spawnSync,execFileSync}=require('node:child_process')
 const os=require('node:os'),path=require('node:path')
 const chrome=['google-chrome','chromium'].find(bin=>spawnSync(bin,['--version']).status===0)
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'fm-schedule-'))
 try{
  const file=path.join(dir,'settings.html')
  const mock=`<script>
  // As variáveis do cenário não podem ocupar o escopo global do painel.
  (()=>{
   window.addEventListener('error',e=>document.body.dataset.problem=e.message)
   const initialRows=${fs.readFileSync('presets.json','utf8')}.map(r=>({...r,agc:false,ppm:0,window:1}))
   const ports=initialRows.map((r,i)=>({port:'123456789abc:'+(i+1),path:'1-'+(i+1)}))
   window.confirm=()=>true
   let stations
   const savedBot={enabled:true,configured:true,owner:'123',chat:'-100456'}
   const bots=[savedBot,...[2,3,4].map(bot_id=>({bot_id,enabled:false,configured:false,owner:'',chat:'',stations:[]}))]
   let submission
   window.fetch=async(url,opts)=>({ok:true,json:async()=>{
    if(url==='/state')return {box:{ready:true,version:'0.4.3'},indicator:{label:'Ethernet OK - RF OK',level:'ok'},rows:initialRows,channels:initialRows.map(()=>({}))}
    if(url==='/settings/hdmi')return {ports:[],active:'inactive',startup:'disabled',loaded:'loaded'}
    if(url==='/settings/storage')return {storage:{capacity:32000000000,total:31000000000,used:15500000000,available:14200000000,boot:true}}
    if(url==='/receivers'){stations=JSON.parse(opts.body);return {retuned:[1,2,3,4]}}
    if(url==='/settings')return {rows:initialRows,ports,bot:savedBot,bots,gains:[14.4],windows:[1],viewers:['teste']}
    if(url==='/viewers')return {viewers:['teste',JSON.parse(opts.body).name]}
    submission=JSON.parse(opts.body)
    return {...savedBot,reminders:submission.reminders,technicians:submission.technicians,stations:submission.stations,alert_types:submission.alert_types,routes:submission.routes,daily_enabled:submission.daily_enabled,daily_time:submission.daily_time}
   }})
   setTimeout(()=>{
    const el=id=>document.getElementById(id)
    if(!el('dailyTime').disabled||el('dailyEnabled').disabled)return
    el('dailyEnabled').click()
    if(el('dailyTime').disabled)return
    if(!el('alerts_group').checked||el('alerts_private').checked||!el('reports_group').checked)return
    el('tgStation2').click()
    el('tgStation3').click()
    el('tgType1silence').click()
    el('tgType4clip').click()
    el('rem1enabled').click()
    el('repeat1rf').click()
    el('rem1interval').value='7'
    el('technicians').value='321, 456'
    el('alerts_private').click()
    el('reports_private').click()
    el('dailyTime').value='17:45'
    el('dailyTime').dispatchEvent(new Event('input',{bubbles:true}))
    for(let i=0;i<4;i++){el('use'+i).click();el('port'+i).value=ports[i].port}
    el('radioForm').requestSubmit()
    el('botForm').requestSubmit()
    el('viewerName').value='plantao'
    el('viewerPassword').value='1'
    el('accessForm').requestSubmit()
    setTimeout(()=>{
     const ok=stations?.length===4&&stations.every((r,i)=>r.enabled&&r.port===ports[i].port)&&submission?.daily_enabled&&submission.daily_time==='17:45'&&submission.token===''
      &&submission.bot_id===1&&submission.stations.join()==='1,4'
      &&!submission.alert_types[1].includes('silence')&&submission.alert_types[4].includes('silence')
      &&el('typeRow2').hidden&&!el('typeRow4').hidden&&!el('tgType4clip').checked
      &&document.querySelectorAll('#botTypes fieldset:not([hidden]) input[id^=tgType]').length===14
      &&submission.reminders[1].interval===7&&submission.reminders[1].types.join()==='rf'
      &&submission.technicians.join()==='321,456'&&el('repeat1rf').checked&&el('repeat1silence').disabled
      &&Array.from(document.querySelectorAll('#botTypes fieldset:not([hidden]) label')).filter(node=>!node.closest('[hidden]')).every(node=>node.offsetWidth>0&&node.getBoundingClientRect().right<=innerWidth)
      &&document.querySelectorAll('#botPicker button').length===4
      &&document.querySelectorAll('#botStations input').length===4
      &&Array.from(document.querySelectorAll('#botStations label,#botPicker button')).every(node=>node.offsetWidth>0&&node.getBoundingClientRect().right<=innerWidth)
      &&el('dailyEnabled').checked&&el('dailyTime').value==='17:45'&&el('botMsg').textContent.includes('17:45')
      &&submission.routes.alerts.join()==='private,group'&&submission.routes.reports.join()==='private,group'
      &&['alerts_private','alerts_group','reports_private','reports_group'].every(id=>el(id).checked&&el(id).offsetWidth>0&&el(id).getBoundingClientRect().right<=innerWidth)
      &&el('cardMeter').value===50&&el('cardMeter').offsetWidth>0&&el('cardCapacity').textContent==='32,00 GB'
      &&el('cardAvailable').getBoundingClientRect().right<=innerWidth
      &&el('dailyTime').getBoundingClientRect().right<=innerWidth
      &&el('viewerPassword').value===''&&el('viewerList').children.length===2
      &&el('saveViewer').getBoundingClientRect().right<=innerWidth&&el('saveViewer').offsetWidth>0
     el('name3').value='89 FM'
     el('name3').dispatchEvent(new Event('input',{bubbles:true}))
     const validSwap=!el('swap3').hidden&&el('swap0').hidden&&el('keep3b1').checked&&el('opt3b2').hidden
      &&el('reset3').offsetWidth>0&&el('reset3').getBoundingClientRect().right<=innerWidth
     document.body.dataset.scheduled=String(ok&&validSwap)
    },100)
   },150)
  })()
  </script>`
  const page=fs.readFileSync('admin.html','utf8').replaceAll('location.pathname',"'/configuracoes'")
  new vm.Script(mock.split('<script>')[1].split('</script>')[0]+';\n'+page.split('<script>')[1].split('</script>')[0])
  if(!chrome||process.getuid?.()===0)return
  fs.writeFileSync(file,page.replace('<script>',()=>mock+'<script>'))
  for(const size of ['390,850','1366,900']){
   const out=execFileSync(chrome,['--headless','--disable-gpu','--no-first-run','--user-data-dir='+dir+'/profile',
    '--window-size='+size,'--virtual-time-budget=700','--dump-dom','file://'+file],{encoding:'utf8',timeout:30000,stdio:['ignore','pipe','pipe']})
   assert(out.includes('data-scheduled="true"'),size+' '+out.match(/<body[^>]*>/)?.[0]+' '+out.match(/id="botMsg"[^>]*>[^<]*/)?.[0]+' '+out.match(/id="fatal"[^>]*>[^<]*/)?.[0])
   console.log('Chrome OK · quatro bots e filtros de alerta por emissora · '+size)
  }
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}
scheduleChrome()
