'use strict'
const http = require('node:http')
const colors={MAIN:0x168344,BACKUP:0xc8343f,MIXED:0x9a7117,OFFLINE:0xa52228,UNKNOWN:0xa52228,STALE:0xa52228,EMPTY:0x454950,READY:0x30343a}
const validId=id=>id==='all'||/^[a-f0-9]{12}$/.test(id)
function group(s,id){return id==='all'?{id:'all',name:'ALL',state:s?.global_state}:s?.groups?.find(g=>g.id===id)}
function state(s,id){if(!s||s.online!==true)return 'OFFLINE';if(s.feedback_fresh!==true)return 'STALE';return group(s,id)?.state||'UNKNOWN'}
function style(s,id,target){const st=state(s,id), name=group(s,id)?.name||'Q8'; let label, bg
 if(st==='MAIN'||st==='BACKUP'){const active=target==='toggle'||target.toUpperCase()===st;label=active?`${st} LIVE`:`${target.toUpperCase()} READY`;bg=active?colors[st]:colors.READY}
 else {label=st;bg=colors[st]??colors.UNKNOWN}
 return {text:`${name}\n${label}`,bgcolor:bg,color:0xffffff}
}
function request(port,token,path,method='GET',deadlineMs) {return new Promise((resolve,reject)=>{const req=http.request({host:'127.0.0.1',port,path,method,headers:{Authorization:'Bearer '+token,Accept:'application/json',...(deadlineMs===undefined?{}:{'X-Q8-Deadline-Ms':String(deadlineMs)})},timeout:1800},res=>{let raw='';res.setEncoding('utf8');res.on('data',chunk=>{raw+=chunk;if(raw.length>1000000)req.destroy(new Error('Response too large'))});res.on('error',reject);res.on('end',()=>{try{const data=JSON.parse(raw);if(res.statusCode<200||res.statusCode>=300)throw Error(`HTTP ${res.statusCode}: ${data.error||'Request failed'}`);resolve(data)}catch(e){reject(e)}})});req.on('timeout',()=>req.destroy(Error('Controller timeout')));req.on('error',reject);req.end()})}
const audioStates=['AVAILABLE','AUDIO_LOST','VIDEO_LOST','MUTED','TEST_TONE','NO_AUDIO','DISABLED','UNKNOWN']
const validAudioId=id=>typeof id==='string'&&/^\d{1,10}:(?:-1|\d{1,2})$/.test(id)
function audioState(s,id){if(!s?.online||!s.feedback_fresh||!validAudioId(id))return 'UNKNOWN';const st=s.audio_inputs?.find(r=>r.id===id)?.status;return audioStates.includes(st)?st:'UNKNOWN'}
function audioStyle(s,id){const st=audioState(s,id);const row=s?.audio_inputs?.find(r=>r.id===id);const name=row?row.name+(row.channel>=0?' CH '+(row.channel+1):''):'Input audio';const bg=st==='AVAILABLE'?colors.MAIN:['AUDIO_LOST','VIDEO_LOST'].includes(st)?colors.BACKUP:['MUTED','TEST_TONE'].includes(st)?colors.MIXED:colors.EMPTY;return {text:name+'\n'+st.replaceAll('_',' '),bgcolor:bg,color:0xffffff}}
const rxStates=['SIGNAL','LOW','SILENT','CLIP','WAITING','NO_PACKETS','ERROR','STALE','UNKNOWN']
const validRxId=id=>typeof id==='string'&&/^rx-[a-f0-9]{24}$/.test(id)
function rxRow(s,id){return validRxId(id)&&Array.isArray(s?.audio_rx)?s.audio_rx.find(r=>r.id===id&&r.source==='aes67_pcm'):undefined}
function rxState(s,id){const r=rxRow(s,id);if(!r)return 'UNKNOWN';if(r.fresh!==true)return 'STALE';if(!rxStates.includes(r.status))return 'UNKNOWN';if(['SIGNAL','LOW','SILENT','CLIP'].includes(r.status)&&r.sample_valid!==true)return 'UNKNOWN';return r.status}
function rxStyle(s,id){const r=rxRow(s,id),st=rxState(s,id),label=r?String(r.name)+' '+String(r.label||'CH '+r.channel):'AES67 RX';const value=r?.sample_valid===true&&['SIGNAL','LOW','SILENT','CLIP'].includes(st)?(Number.isFinite(r.peak_dbfs)?' '+r.peak_dbfs.toFixed(1)+' dBFS':st==='SILENT'||st==='CLIP'?' −∞ dBFS':''):'';
 const bg=st==='SIGNAL'?colors.MAIN:['CLIP','NO_PACKETS','ERROR'].includes(st)?colors.BACKUP:st==='LOW'?colors.MIXED:colors.EMPTY;return {text:label+'\n'+st.replaceAll('_',' ')+value,bgcolor:bg,color:0xffffff}}
module.exports={rxStates,validRxId,rxState,rxStyle,colors,validId,group,state,style,request,audioStates,validAudioId,audioState,audioStyle}
