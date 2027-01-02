/* DESK SETTINGS: every number of the one desk (money, trades per day, score, stops, profit ladder, daily target ...) can be changed here.
   Values are read from and saved to the laptop runner only (/api/desk, /desk/settings); nothing is guessed when the runner cannot be reached. */
(function(){
'use strict';
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
window.deskSettings=async function(host){
 if(!host||typeof LIVE_URL==='undefined')return;
 if(host.dataset.busy==='1'||host.querySelector('input:focus'))return;
 host.dataset.busy='1';
 try{
  const c=new AbortController(),t=setTimeout(()=>c.abort(),4000);
  const r=await fetch(LIVE_URL+'/api/desk',{signal:c.signal});clearTimeout(t);
  if(!r.ok)throw new Error('status '+r.status);
  const D=await r.json();
  if(host.dataset.drawn==='1'&&host.dataset.sig===JSON.stringify(D.fields.map(f=>f.value)))return;
  host.dataset.sig=JSON.stringify(D.fields.map(f=>f.value));host.dataset.drawn='1';
  const P=D.paper||{},pct=Math.min(100,Math.round((P.trades||0)*100/Math.max(1,P.needed||1)));
  host.innerHTML='<div class="card"><h3>⚙️ Desk settings - change any number, it applies at once</h3>'+
   '<div style="margin:4px 0 10px"><b>Paper record toward live:</b> '+(P.trades||0)+' of '+(P.needed||'?')+' closed trades · wins '+(P.wins||0)+' · net ₹'+(P.net==null?'—':P.net)+(P.win_rate==null?'':' · win rate '+P.win_rate+'%')+
   '<div style="height:6px;border-radius:3px;background:#ffffff22;max-width:420px;margin-top:4px;overflow:hidden"><div style="height:100%;width:'+pct+'%;background:'+(P.ready?'#2FE39A':'#FFB84D')+'"></div></div>'+
   '<div class="mut" style="font-size:12px;margin-top:3px">'+E(P.note||'')+'</div></div>'+
   '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px">'+
   D.fields.map(f=>'<label style="display:block"><span style="font-weight:600">'+E(f.label)+'</span><br><input data-k="'+E(f.key)+'" value="'+E(f.value)+'" style="width:100%;max-width:140px;padding:6px;border-radius:6px;border:1px solid #ffffff44;background:#0b1220;color:inherit"><br><span class="mut" style="font-size:11px">'+E(f.help)+(f.kind==='num'?' (allowed '+f.min+' to '+f.max+')':'')+'</span></label>').join('')+
   '</div><div class="row" style="margin-top:10px"><button class="btn" id="dsSave">Save &amp; apply</button><span id="dsMsg" class="mut"></span></div></div>';
  host.querySelector('#dsSave').onclick=async()=>{
   const body={};host.querySelectorAll('input[data-k]').forEach(i=>{body[i.dataset.k]=i.value});
   const m=host.querySelector('#dsMsg');m.textContent='Saving…';
   try{const r2=await fetch(LIVE_URL+'/desk/settings',{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body:JSON.stringify(body)});
    const j=await r2.json().catch(()=>({}));m.textContent=(r2.ok?'✅ ':'⚠️ ')+(j.msg||('status '+r2.status));
    if(r2.ok){host.dataset.drawn='0'}}catch(e){m.textContent='The laptop runner did not answer - nothing was changed'}};
 }catch(e){
  if(host.dataset.drawn!=='1')host.innerHTML='<div class="card"><h3>⚙️ Desk settings</h3><p class="mut">Not available: the laptop runner (VISION-LIVE.bat) is not reachable, or it is an older version. Start it and refresh.</p></div>';
 }finally{host.dataset.busy='0'}
};
})();
