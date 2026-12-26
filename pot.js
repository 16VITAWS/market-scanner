/* DAILY POT: the ONE shared money pot (default Rs 15,000) for every paper strategy, and the Rs 1,000 profit lock.
   Runs on every screen: a small money chip bottom-right; when the net profit reaches the target a clear question with a countdown appears
   (Close all and bank it / Keep trading). Data comes ONLY from the laptop runner (/api/pot). If it cannot be reached the chip hides - nothing is guessed. */
(function(){
'use strict';
if(typeof LIVE_URL==='undefined')return;
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const N=(n,d=0)=>n==null||isNaN(n)?'—':Number(n).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const S=n=>n==null||isNaN(n)?'—':(n>0?'+':'')+N(n,2);
const C=n=>n==null||isNaN(n)||n===0?'':n>0?'#2FE39A':'#FF6B6B';
let P=null,at=0,msg='';
const box=document.createElement('div');box.id='potBox';
box.style.cssText='position:fixed;z-index:9999;right:12px;bottom:12px;max-width:min(400px,calc(100vw - 24px));font:13px system-ui,sans-serif;color:#E8EEF8';
(document.body||document.documentElement).appendChild(box);
const left=()=>P&&P.ask_seconds_left!=null?Math.max(0,P.ask_seconds_left-Math.floor((Date.now()-at)/1000)):null;
async function post(path){msg='Sending…';draw();try{const r=await fetch(LIVE_URL+path,{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body:'{}'});const j=await r.json().catch(()=>({}));msg=(j&&j.msg)||(r.ok?'Done':'Could not do it (status '+r.status+')')}catch(e){msg='The laptop runner did not answer - press again'}
  await poll()}
function draw(){
 if(!P||!P.on){box.innerHTML='';return}
 const card='background:#0B1220f2;border:1px solid #ffffff2a;border-radius:12px;padding:10px 12px;box-shadow:0 6px 24px #0008';
 if(P.status==='ASKING'){
  const s=left();
  box.innerHTML='<div style="'+card+';border:2px solid #FFB84D"><div style="font-weight:800;font-size:15px">💰 Net profit ₹'+N(P.net,0)+' - target ₹'+N(P.target)+' reached</div>'+
   '<div style="margin:6px 0">Close every paper trade and bank it?'+(s!=null?' No answer in <b>'+s+'</b> s = I close everything for you (if the profit is still ₹'+N(P.target)+' or more).':'')+'</div>'+
   '<button id="potClose" style="padding:8px 14px;border-radius:8px;border:0;background:#2FE39A;color:#032;font-weight:800;cursor:pointer">Close all &amp; bank it</button>'+
   '<button id="potKeep" style="padding:8px 14px;border-radius:8px;border:1px solid #ffffff55;background:transparent;color:inherit;cursor:pointer;margin-left:6px">Keep trading '+N(P.keep_min||15)+' min</button>'+
   '<div style="font-size:12px;margin-top:6px;opacity:.8">'+E(msg)+'</div></div>';
  box.querySelector('#potClose').onclick=()=>post('/pot/close');box.querySelector('#potKeep').onclick=()=>post('/pot/keep');return}
 if(P.status==='DONE'){
  box.innerHTML='<div style="'+card+';border-color:#2FE39A99">✅ <b>Profit banked: ₹'+N(P.banked,2)+'</b> (net of all charges)<br><span style="opacity:.8">'+P.closed_n+' position(s) closed '+(P.done_by==='you'?'by you':'automatically after no answer')+' at '+E(String(P.done_at||'').slice(11,16))+'. No new trade today.</span></div>';return}
 const w=P.status==='SNOOZED'?' · asking again later':'';
 box.innerHTML='<div style="'+card+'" title="One shared pot for every paper strategy">💰 Pot ₹'+N(P.capital)+' · free <b>₹'+N(P.free)+'</b> · net today <b style="color:'+C(P.net)+'">₹'+S(P.net)+'</b> / ₹'+N(P.target)+w+
  '<div style="height:5px;border-radius:3px;background:#ffffff1f;margin-top:6px;overflow:hidden"><div style="height:100%;width:'+(P.progress_pct||0)+'%;background:#2FE39A"></div></div>'+
  (P.over>0?'<div style="color:#FFB84D;margin-top:4px">₹'+N(P.over)+' is above the pot (older open trades) - no new trade until it is back under.</div>':'')+
  '<div style="margin-top:6px"><button id="potNow" style="padding:4px 10px;border-radius:7px;border:1px solid #ffffff44;background:transparent;color:inherit;cursor:pointer;font-size:12px">Close all &amp; bank now</button> <span style="opacity:.7;font-size:12px">'+E(msg)+'</span></div></div>';
 box.querySelector('#potNow').onclick=()=>{if(P.invested<=0&&P.net===0){msg='Nothing is open or booked yet.';draw();return}post('/pot/close')}}
async function poll(){if(document.hidden)return;
 try{const c=new AbortController(),t=setTimeout(()=>c.abort(),4000);const r=await fetch(LIVE_URL+'/api/pot',{signal:c.signal});clearTimeout(t);if(r.ok){P=await r.json();at=Date.now()}else P=null}catch(e){if(Date.now()-at>20000)P=null}
 draw()}
setInterval(poll,2000);setInterval(()=>{if(P&&P.status==='ASKING')draw()},1000);poll();
/* the detailed card on Home (under "My money") */
if(typeof R!=='undefined'&&typeof R.home==='function'){const prev=R.home;
 R.home=async function(){const r=await prev.apply(this,arguments);
  try{const el=document.querySelector('#s-home');if(!el||!P||!P.on)return r;el.querySelectorAll('.potCard').forEach(x=>x.remove());
   const d=document.createElement('div');d.className='card potCard';
   const rows=(P.rows||[]).map(x=>'<tr><td>'+E(x.account)+'</td><td><b>'+E(x.sym)+'</b></td><td class="num">'+N(x.invested,0)+'</td><td class="num">'+(x.unrealized==null?'<span class="mut">no live price</span>':S(x.unrealized))+'</td></tr>').join('')||'<tr><td colspan="4" class="mut">Nothing is open - the whole pot is free.</td></tr>';
   const rk=(P.ranking||[]).map(x=>'<tr><td>'+E(x.name)+'</td><td class="num">'+x.trades+'</td><td class="num" style="color:'+C(x.net)+'">'+S(x.net)+'</td><td class="mut">'+E(x.note)+'</td></tr>').join('');
   const tl=(l,v,c)=>'<div class="card" style="flex:1;min-width:130px"><div class="mut">'+l+'</div><b style="font-size:19px'+(c?';color:'+c:'')+'">'+v+'</b></div>';
   d.innerHTML='<h3>🏦 Daily pot - the only money in use <span class="tag PAPER">PAPER</span></h3><div style="display:flex;flex-wrap:wrap;gap:8px;margin:6px 0">'+tl('Pot (all strategies together)','₹'+N(P.capital))+tl('In open trades now','₹'+N(P.invested))+tl('Free to use','₹'+N(P.free))+tl('Net today (after all charges)','₹'+S(P.net),C(P.net))+tl('Target','₹'+N(P.target))+'</div>'+
    '<ul class="mut" style="margin:4px 0 8px 18px">'+(P.rules||[]).map(x=>'<li>'+E(x)+'</li>').join('')+'</ul>'+
    '<div style="overflow:auto"><table><thead><tr><th>Strategy</th><th>Open trade</th><th class="num">In it ₹</th><th class="num">Profit now ₹ (after exit charges)</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
    '<h4 style="margin:10px 0 2px">Which strategy has earned the right to trade (real saved results only)</h4><div style="overflow:auto"><table><thead><tr><th>Strategy</th><th class="num">Closed trades</th><th class="num">Net ₹</th><th>Status</th></tr></thead><tbody>'+rk+'</tbody></table></div>'+
    ((P.blind||[]).length?'<p class="neg" style="font-size:12px">Not counted (no fresh live price): '+E(P.blind.join(' · '))+'</p>':'')+
    ((P.log||[]).length?'<h4 style="margin:10px 0 2px">What the pot did today</h4><div class="mut" style="font-size:12px">'+P.log.map(x=>E(x.time)+' - '+E(x.msg)).join('<br>')+'</div>':'');
   el.insertBefore(d,el.children[1]||null)}catch(e){}
  return r}}
})();
