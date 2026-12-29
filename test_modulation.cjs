// Valida o JS servido, o desenho e a seleção por slot sem dependências no CI.
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm')
const panel=fs.readFileSync('painel.html','utf8')
const page=fs.readFileSync('modulacao.html','utf8')
const code=page.split('<script>')[1].split('</script>')[0].replace('// SHARED LISTEN',
 panel.split('// BEGIN LISTEN')[1].split('// END LISTEN')[0])
const noop=()=>{}
const canvas=process.env.FM_TEST_CANVAS?require('@napi-rs/canvas'):null
const stub=new Proxy({measureText:s=>({width:s.length*12}),createLinearGradient:()=>({addColorStop:noop})},{get:(o,k)=>o[k]||noop})
const nodes={},images={}
class Element{
 constructor(){this.style={setProperty:noop};this.children=[];this.dataset={}}
 set innerHTML(html){for(const [,id] of html.matchAll(/id="([^"]+)"/g))nodes[id]=new Element()}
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
nodes.graphBox.clientWidth=1226
const stations=[{slot:1,name:'Classic Pan',mhz:88.3,enabled:true},{slot:4,name:'107 FM',mhz:107.5,enabled:true}]
const data={slot:1,stations,identity:'a',live:true,can_listen:true,gain:32.8,
 settings:{limit:110,us:75,trim:0,hold:3},current:{total:102.2,robust:103.1,peak:108.3,positive:76.6,negative:-76,quality:'Alta',injection:[9,3.2,2.4,2.3,2.1]},
 signal:{audio:-9.6,rf:-16.8,clip:0},carrier:{ppm:1.41},acquisition:{receiving:true,gaps:0},
 series:Array.from({length:240},(_,i)=>[59.75-i/4,i===90?null:95+Math.sin(i*1.74)*5+9*Math.sin(i*.4),[9,3.2,2.4,2.3,2.1].map(v=>v+Math.sin(i*.1)*.2)])}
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
  const out=canvas.createCanvas(1848,860),g=out.getContext('2d')
  g.fillStyle='#080e18';g.fillRect(0,0,1848,860)
  for(const [id,x,y] of [['graph',0,0],['dial',1246,0],['meter',0,546],['injection',704,546],['confidence',1246,546]])g.drawImage(images[id],x,y)
  fs.writeFileSync(process.env.FM_TEST_CANVAS,out.toBuffer('image/png'))
 }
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
 nodes.us.value='50'
 await nodes.form.onsubmit({preventDefault:noop})
 await turn()
 assert.equal(posted.settings.us,50)
 assert.equal(posted.before.us,75)
 data.read_only=true;data.signal=null;data.current={quality:'Sem leitura'};data.series=[]
 nodes.graphBox.clientWidth=350
 nodes.list.children[1].onclick()
 await turn()
 assert.equal(nodes.name.textContent,'107 FM')
 assert.equal(nodes.graph.width,680)
 assert.equal(nodes.settings.disabled,true)
 assert.equal(nodes.play0.disabled,true)
 assert.doesNotMatch(nodes.dial['aria-label'],/102,2%/)
 assert.equal(nodes.content.hidden,false)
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
   'el("dial").getAttribute("aria-label").includes("102,2%")&&document.documentElement.scrollWidth<=innerWidth+1)},350)</script>'
  const doc=page.split('<script>')[0].replace('</header>',()=>account+'</header>')+mock+'<script>'+code+'</script></body></html>'
  fs.writeFileSync(file,doc)
  for(const size of ['1920,1080','520,840']){
   const out=execFileSync(chrome,['--headless','--disable-gpu','--no-first-run','--user-data-dir='+dir+'/profile',
    '--window-size='+size,'--virtual-time-budget=800','--dump-dom','file://'+file],{encoding:'utf8',timeout:25000,stdio:['ignore','pipe','pipe']})
   assert(out.includes('data-ready="true"'),'Modulação · '+size+' '+out.match(/<body[^>]*>/)?.[0])
   console.log('Chrome OK · Modulação · '+size)
  }
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}
browserCheck()
