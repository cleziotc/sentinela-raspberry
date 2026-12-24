// Mesmos fragmentos enviados pelo servidor, sem senhas ou contas reais.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const {spawnSync,execFileSync}=require('node:child_process')
const source=fs.readFileSync('admin.html','utf8')
const template=id=>source.split('<template id="'+id+'">')[1].split('</template>')[0]
const login=template('login'),account=template('account')
const script=html=>html.split(/<script[^>]*>/)[1].split('</script>')[0]
const node=()=>({value:'',type:'password',firstElementChild:{},setAttribute(k,v){this[k]=v},focus(){},contains(){return false}})
function context(){
 const nodes={},events={},requests=[],routes=[]
 const document={body:{},getElementById:id=>nodes[id]??=node(),addEventListener:(k,f)=>events[k]=f}
 const ctx={document,AbortSignal,location:{search:'',replace:path=>routes.push(path)},
   addEventListener:(k,f)=>events[k]=f,localStorage:{setItem(){}},
   setInterval(fn){events.tick=fn},setTimeout(){},clearTimeout(){},
   fetch:async(url,o)=>{requests.push([url,o]);return {ok:true,status:200,headers:{get:()=>String(900000)}}}}
 ctx.window=ctx
 return {nodes,events,requests,routes,ctx}
}
async function signIn(){
 const {nodes,requests,routes,ctx}=context()
 vm.runInNewContext(script(login),ctx)
 ctx.document.getElementById('username').value=' fm '
 nodes.password.value='abc: x'
 nodes.eye.onclick()
 assert.equal(nodes.password.type,'text')
 await nodes.signin.onsubmit({preventDefault(){}})
 assert.equal(requests[0][0],'/login')
 assert.equal(requests[0][1].headers['X-FM-Panel'],'1')
 assert.deepEqual(JSON.parse(requests[0][1].body),{name:'fm',password:'abc: x'})
 assert.equal(nodes.password.value,'')
 assert.deepEqual(routes,['/'])
}
async function session(){
 for(const scenario of ['idle','activity','logout','revoked','otherTab']){
  let now=1000
  const {nodes,requests,routes,ctx,events}=context()
  ctx.Date={now:()=>now}
  ctx.document.getElementById('account').dataset={page:'demo',remaining:900000}
  vm.runInNewContext(script(account),ctx)
  now+=849000;events.tick()
  assert.equal(nodes.idleNote.hidden,false)
  assert.equal(requests.length,0)
  if(scenario==='activity'){
   await nodes.continue.onclick()
   assert.equal(requests[0][0],'/session/activity')
   now+=61000;events.tick()
   assert.equal(nodes.idleNote.hidden,true)
   assert.equal(routes.length,0)
   now+=840000
  }
  if(scenario==='logout'){
   await nodes.logout.onclick()
   assert.equal(requests[0][0],'/logout')
   assert.equal(requests[0][1].headers['X-FM-Session'],'demo')
  }else if(scenario==='otherTab'){
   events.storage({key:'fm-exit',newValue:'demo'})
  }else if(scenario==='revoked'){
   ctx.fetch=async()=>({status:401})
   await assert.rejects(ctx.fmFetch('/state'))
  }else{
   now+=51000;events.tick()
  }
  assert.equal(ctx.document.body.hidden,true)
  assert.equal(ctx.fmLeaving,true)
  assert.deepEqual(routes,[['logout','otherTab'].includes(scenario)?'/login':'/login?expirada'])
 }
 console.log('Sessões OK · entrada, expiração, renovação, revogação e saída em duas abas')
}
signIn().then(session).catch(e=>{console.error(e);process.exitCode=1})

function chrome(){
 const bin=['google-chrome','chromium'].find(b=>spawnSync(b,['--version']).status===0)
 if(!bin||process.getuid?.()===0)return
 const dir=fs.mkdtempSync(require('node:os').tmpdir()+'/fm-login-')
 try{
  for(const size of ['390,850','1366,900']){
   const html=login.replace('</body>',`<script>
    window.fetch=async()=>({ok:false,status:401})
    const by=id=>document.getElementById(id)
    by('username').value='usuario'
    by('password').value='1234'
    by('eye').click()
    const visible=by('password').type==='text'
    by('signin').requestSubmit()
    setTimeout(()=>{
     const ready=visible&&by('password').type==='password'&&by('password').value===''
       &&by('message').textContent.includes('incorretos')&&by('enter').offsetWidth>150
       &&document.documentElement.scrollWidth<=innerWidth+1&&document.querySelector('.land').getBoundingClientRect().width>0
     document.body.dataset.ready=String(ready)
    },150)
   </script></body>`)
   fs.writeFileSync(dir+'/page.html',html)
   const out=execFileSync(bin,['--headless','--disable-gpu','--no-first-run','--user-data-dir='+dir+'/profile',
     '--window-size='+size,'--virtual-time-budget=700','--dump-dom','file://'+dir+'/page.html'],{encoding:'utf8',timeout:30000,stdio:['ignore','pipe','pipe']})
   assert(out.includes('data-ready="true"'),size+' '+out.match(/<body[^>]*>/)?.[0])
   console.log('Chrome OK · tela de login · '+size)
  }
 }finally{fs.rmSync(dir,{recursive:true,force:true})}
}
chrome()
