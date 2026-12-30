const {test}=require('node:test'),assert=require('node:assert/strict'),http=require('node:http');const {state,style,request,validId}=require('./logic')
const id='012345abcdef', snapshot={online:true,feedback_fresh:true,global_state:'MAIN',groups:[{id,name:'Wall',state:'BACKUP'}]}
test('main / backup / toggle styles use readback',()=>{assert.equal(style(snapshot,'all','main').text,'ALL\nMAIN LIVE');assert.equal(style(snapshot,id,'backup').text,'Wall\nBACKUP LIVE');assert.equal(style(snapshot,id,'main').text,'Wall\nMAIN READY');assert.equal(style(snapshot,id,'toggle').text,'Wall\nBACKUP LIVE')})
test('offline, stale, mixed, empty and missing groups never indicate LIVE',()=>{for(const [s,g,expected] of [[null,id,'OFFLINE'],[{...snapshot,feedback_fresh:false},id,'STALE'],[{...snapshot,global_state:'MIXED'},'all','MIXED'],[{...snapshot,global_state:'EMPTY'},'all','EMPTY'],[snapshot,'missing','UNKNOWN']]){assert.equal(state(s,g),expected);assert(!style(s,g,'toggle').text.includes('LIVE'))}})
test('group IDs cannot create arbitrary paths',()=>{assert(validId(id));assert(validId('all'));assert(!validId('../status'));assert(!validId('x'))})
test('real HTTP client authenticates and rejects unauthorized',async()=>{const server=http.createServer((req,res)=>{res.setHeader('Content-Type','application/json');if(req.headers.authorization!=='Bearer good'){res.statusCode=401;return res.end(JSON.stringify({error:'Bearer token required'}))}res.end(JSON.stringify(snapshot))});await new Promise(r=>server.listen(0,'127.0.0.1',r));try{assert.deepEqual(await request(server.address().port,'good','/api/v1/status'),snapshot);await assert.rejects(request(server.address().port,'bad','/api/v1/status'),/401/)}finally{server.close()}})
test('module registers matching action and feedback presets with mocked SDK',async()=>{const Module=require('node:module'),old=Module._load;let Type;class Base{setActionDefinitions(x){this.actions=x}setFeedbackDefinitions(x){this.feedbacks=x}setPresetDefinitions(structure,x){this.structure=structure;this.presets=x}setVariableDefinitions(x){assert(!Array.isArray(x));this.defs=x}setVariableValues(x){this.vars={...this.vars,...x}}checkFeedbacks(){}updateStatus(){}log(){}};Module._load=function(name,...args){if(name==='@companion-module/base')return {InstanceBase:Base,InstanceStatus:{Ok:'ok',ConnectionFailure:'fail',Connecting:'connecting'},runEntrypoint:t=>Type=t};return old.call(this,name,...args)};try{Type=require('./main')}finally{Module._load=old}const m=new Type();m.apply(snapshot);const p=m.presets[id+'_backup'];assert.equal(p.type,'simple');assert.equal(p.style.text,'Wall\nBACKUP');assert.deepEqual(p.previewStyle,p.style);assert.equal(m.presets.all_main.style.text,'ALL\nMAIN');assert.equal(m.presets.all_backup.style.text,'ALL\nBACKUP');assert.equal(m.structure.length,1);assert.deepEqual(m.structure[0].definitions.slice(0,3),['all_main','all_backup','all_toggle']);assert.deepEqual(m.structure[0].definitions,['all_main','all_backup','all_toggle',id+'_main',id+'_backup',id+'_toggle']);assert(!('test_simple' in m.presets));assert(!('test_layered' in m.presets));assert.equal(p.feedbacks.length,7);const live=p.feedbacks.find(x=>x.options.state==='BACKUP');assert.equal(live.style.bgcolor,0xc8343f);assert.equal(live.style.text,'Wall\nBACKUP LIVE');assert.equal(m.presets.all_main.feedbacks.find(x=>x.options.state==='MAIN').style.text,'ALL\nMAIN LIVE');assert.equal(m.presets.all_backup.feedbacks.find(x=>x.options.state==='MAIN').style.text,'ALL\nBACKUP READY');assert(m.structure.some(s=>s.definitions.includes(id+'_backup')));assert.deepEqual(m.feedbacks.live.affectedProperties,['text','bgcolor','color']);assert.equal(p.steps[0].down[0].actionId,'switch_backup');assert.equal(m.feedbacks.live.callback({options:{group:id,target:'backup'}}).text,'Wall\nBACKUP LIVE');assert.equal(m.vars[`group_${id}_state`],'BACKUP');m.apply(null);assert.equal(m.vars[`group_${id}_state`],'OFFLINE');assert(m.presets[id+'_backup']);assert.match(m.feedbacks.live.callback({options:{group:id,target:'backup'}}).text,/OFFLINE/)})
test('module action callback sends both directions and reads confirmed feedback',async()=>{
 const Module=require('node:module'),old=Module._load;class Base{setActionDefinitions(x){this.actions=x}setFeedbackDefinitions(x){this.feedbacks=x}setPresetDefinitions(s,x){this.presets=x}setVariableDefinitions(){}setVariableValues(x){this.vars={...this.vars,...x}}checkFeedbacks(){}updateStatus(){}log(){}}
 Module._load=function(name,...args){if(name==='@companion-module/base')return {InstanceBase:Base,InstanceStatus:{Ok:'ok',ConnectionFailure:'fail',Connecting:'connecting'}};return old.call(this,name,...args)};let Type;try{delete require.cache[require.resolve('./main')];Type=require('./main')}finally{Module._load=old}
 let active='MAIN',posts=[],reads=0;const job='a'.repeat(32);const server=http.createServer((req,res)=>{res.setHeader('Content-Type','application/json');if(req.headers.authorization!=='Bearer good'){res.statusCode=401;return res.end('{}')}if(req.method==='POST'){posts.push(req.url);active=req.url.endsWith('/backup')?'BACKUP':'MAIN';res.statusCode=202;return res.end(JSON.stringify({job,state:'queued'}))}if(req.url.includes('/jobs/'))return res.end(JSON.stringify({job,state:'confirmed'}));reads++;return res.end(JSON.stringify({...snapshot,global_state:active,remote_enabled:true,armed:true,ready:reads!==1,feedback_fresh:true}))});await new Promise(r=>server.listen(0,'127.0.0.1',r));try{const m=new Type();m.epoch=1;m.config={port:server.address().port,token:'good'};m.apply(snapshot);for(const target of ['backup','main']){const p=m.presets['all_'+target];await m.actions[p.steps[0].down[0].actionId].callback({options:p.steps[0].down[0].options});assert.equal(m.vars.last_result,'CONFIRMED');assert.equal(m.vars.global_state,target.toUpperCase())}assert.deepEqual(posts,['/api/v1/groups/all/backup','/api/v1/groups/all/main'])}finally{server.close()}
})
test('global presets are registered before any successful device read and survive disconnect',async()=>{
 const Module=require('node:module'),old=Module._load;class Base{setActionDefinitions(x){this.actions=x}setFeedbackDefinitions(x){this.feedbacks=x}setPresetDefinitions(s,x){this.presets=x;this.registrations=(this.registrations||0)+1}setVariableDefinitions(){}setVariableValues(){}checkFeedbacks(){}updateStatus(){this.statusUpdates=(this.statusUpdates||0)+1}log(){}}
 Module._load=function(name,...args){if(name==='@companion-module/base')return {InstanceBase:Base,InstanceStatus:{Ok:'ok',ConnectionFailure:'fail',Connecting:'connecting'}};return old.call(this,name,...args)};let Type;try{delete require.cache[require.resolve('./main')];Type=require('./main')}finally{Module._load=old}
 const m=new Type();m.poll=()=>{};await m.configUpdated({});assert.equal(m.registrations,1);assert.equal(Object.keys(m.presets).length,3);assert.deepEqual(Object.keys(m.presets),['all_main','all_backup','all_toggle']);m.apply(null);assert.equal(m.registrations,1);m.apply(snapshot);assert.equal(m.registrations,2);m.apply(snapshot);m.apply(null);assert.equal(m.registrations,2);assert(m.presets.all_main&&m.presets.all_backup);m.reportStatus('fail','offline');m.reportStatus('fail','offline');assert.equal(m.statusUpdates,2);await m.destroy()
})
test('embedded audio availability is distinct from amplitude, stale, and loss',()=>{
 const {audioState,audioStyle}=require('./logic');const id='1280:0';const s={...snapshot,audio_inputs:[{id,name:'Playback',channel:0,status:'AVAILABLE',level_dbfs:null}]};assert.equal(audioState(s,id),'AVAILABLE');assert.equal(audioStyle(s,id).text,'Playback CH 1\nAVAILABLE');assert.equal(audioStyle(s,id).bgcolor,0x168344);const lost={...s,audio_inputs:[{...s.audio_inputs[0],status:'AUDIO_LOST'}]};assert.equal(audioStyle(lost,id).bgcolor,0xc8343f);assert.equal(audioState({...lost,feedback_fresh:false},id),'UNKNOWN');assert.equal(audioState(null,id),'UNKNOWN');assert.equal(audioState(s,'../bad'),'UNKNOWN');assert.equal(audioState({...s,audio_inputs:[]},id),'UNKNOWN')
})
test('embedded feedback options register without adding any switch actions',()=>{
 const Module=require('node:module'),old=Module._load;class Base{setActionDefinitions(x){this.actions=x}setFeedbackDefinitions(x){this.feedbacks=x}setPresetDefinitions(s,x){this.presets=x}setVariableDefinitions(){}setVariableValues(){}checkFeedbacks(){}updateStatus(){}log(){}}
 Module._load=function(name,...args){if(name==='@companion-module/base')return {InstanceBase:Base,InstanceStatus:{Ok:'ok',ConnectionFailure:'fail',Connecting:'connecting'}};return old.call(this,name,...args)};let Type;try{delete require.cache[require.resolve('./main')];Type=require('./main')}finally{Module._load=old}
 const m=new Type();const id='1280:0';m.apply({...snapshot,audio_inputs:[{id,name:'Playback',channel:0,status:'AUDIO_LOST'}]});assert(m.presets.all_main);assert.equal(m.feedbacks.audio_live.options[0].choices[0].id,id);assert.equal(m.feedbacks.audio_state.callback({options:{input:id,state:'AUDIO_LOST'}}),true);assert.equal(m.feedbacks.audio_live.callback({options:{input:id}}).bgcolor,0xc8343f);assert(!('mvr_recall' in m.actions))
 assert(!('mvr_match' in m.feedbacks))
 assert(!Object.keys(m.actions).some(k=>k.startsWith('audio')));m.apply(null);assert.equal(m.feedbacks.audio_state.callback({options:{input:id,state:'AUDIO_LOST'}}),false)
})

test('group POSTs carry a deadline and expired jobs are never retried', async () => {
 const Module = require('node:module'), old = Module._load
 let Type
 try {
  Module._load = function(name,...args) {
   if (name === '@companion-module/base') return {InstanceBase:class {log(){} setVariableValues(){}}}
   return old.call(this,name,...args)
  }
  delete require.cache[require.resolve('./main')]
  Type = require('./main')
 } finally { Module._load = old }
 const seen = []
 const server = http.createServer((req,res)=>{
  seen.push([req.method,req.headers['x-q8-deadline-ms']])
  res.setHeader('Content-Type','application/json')
  res.end(JSON.stringify(req.method === 'POST'
   ? {job:'a'.repeat(32),state:'queued'}
   : {state:'failed',detail:'Command expired before execution'}))
 })
 await new Promise(r=>server.listen(0,'127.0.0.1',r))
 const m = new Type()
 m.config = {port:server.address().port,token:'good'}
 m.epoch = 1
 const now = Date.now
 try {
  Date.now = () => 1700000000000
  await assert.rejects(m.switch('all','toggle'),/expired/)
  assert.equal(m.switching,false)
  const pair = [['POST','1700000001500'],['GET',undefined]]
  assert.deepEqual(seen,pair)
 } finally { Date.now = now; server.close() }
})
test('AES67 RX feedback is independent of Q8, validates provenance and never fakes silence',()=>{
 const {rxState,rxStyle}=require('./logic');const id='rx-'+'a'.repeat(24)
 const row={id,name:'Test stream',label:'CH 1',channel:1,source:'aes67_pcm',fresh:true,sample_valid:true,status:'SIGNAL',peak_dbfs:-12.3}
 const s={online:false,feedback_fresh:false,ready:false,audio_rx:[row]}
 assert.equal(rxState(s,id),'SIGNAL');assert.match(rxStyle(s,id).text,/-12.3 dBFS/)
 assert.equal(rxStyle(s,id).bgcolor,0x168344)
 for(const [patch,want] of [[{fresh:false},'STALE'],[{source:'simulation'},'UNKNOWN'],[{sample_valid:false},'UNKNOWN'],[{status:'SILENT',peak_dbfs:null},'SILENT'],[{status:'NO_PACKETS',sample_valid:false},'NO_PACKETS'],[{status:'CLIP'},'CLIP']])assert.equal(rxState({...s,audio_rx:[{...row,...patch}]},id),want)
 assert.equal(rxState(null,id),'UNKNOWN')
 assert(!rxStyle({...s,audio_rx:[{...row,fresh:false}]},id).text.includes('dBFS'))
 assert.equal(rxStyle({...s,audio_rx:[{...row,status:'CLIP'}]},id).bgcolor,0xc8343f)
})

test('RX feedback registers without adding switching actions or changing existing presets',()=>{
 const Module=require('node:module'),old=Module._load;class Base{setActionDefinitions(x){this.actions=x}setFeedbackDefinitions(x){this.feedbacks=x}setPresetDefinitions(s,x){this.presets=x}setVariableDefinitions(){}setVariableValues(){}checkFeedbacks(){}updateStatus(){}log(){}}
 Module._load=function(name,...args){if(name==='@companion-module/base')return {InstanceBase:Base,InstanceStatus:{Ok:'ok',ConnectionFailure:'fail',Connecting:'connecting'}};return old.call(this,name,...args)};let Type;try{delete require.cache[require.resolve('./main')];Type=require('./main')}finally{Module._load=old}
 const m=new Type();const id='rx-'+'1'.repeat(24);const r={id,name:'RX 1',label:'CH 1',source:'aes67_pcm',channel:1,status:'CLIP',sample_valid:true,fresh:true,peak_dbfs:0}
 m.apply({online:false,feedback_fresh:false,ready:false,groups:[],audio_rx:[r]})
 assert(m.presets.all_main);assert.equal(m.feedbacks.rx_live.options[0].choices[0].id,id)
 assert.equal(m.feedbacks.rx_state.callback({options:{rx:id,state:'CLIP'}}),true)
 assert(!('mvr_recall' in m.actions))
 assert(!('mvr_match' in m.feedbacks))
 assert(!Object.keys(m.actions).some(k=>k.startsWith('rx')))
 m.apply(null);assert.equal(m.feedbacks.rx_state.callback({options:{rx:id,state:'CLIP'}}),false)
})
