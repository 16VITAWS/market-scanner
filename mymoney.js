/* MY MONEY: first thing on the Home page. Every PAPER account in one place (where the virtual money is, what is open, profit/loss per strategy),
   plus "Start fresh": reset all paper trading to zero so a new strategy can be judged from a clean sheet.
   Data comes ONLY from the laptop runner's saved paper books. If the runner cannot be reached it says so - nothing is estimated. */
(function(){
'use strict';
if(typeof SECTIONS==='undefined'||typeof R==='undefined')return;const prev=R.home;if(typeof prev!=='function')return;
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const N=(n,d=2)=>n==null||isNaN(n)?'—':Number(n).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const S=n=>n==null||isNaN(n)?'—':(n>0?'+':'')+N(n);
const C=n=>n==null||isNaN(n)?'mut':n>0?'pos':n<0?'neg':'mut';
function tile(l,v,c){return `<div style="flex:1;min-width:120px;background:#ffffff08;border:1px solid #ffffff14;border-radius:10px;padding:8px 10px"><div class="mut" style="font-size:12px">${l}</div><div class="${c||''}" style="font-size:19px;font-weight:800">${v}</div></div>`}
function view(P){
 const t=P.total||{},A=P.accounts||[],O=P.open||[],al=P.allocation||{},sum=Object.values(al).reduce((a,b)=>a+b,0);
 const acc=A.map(a=>`<tr><td><b>${E(a.name)}</b><div class="mut" style="font-size:11px">${E(a.kind)}${a.note?' · '+E(a.note):''}</div></td><td class="num">${a.start?N(a.start,0):'—'}</td><td class="num">${N(a.invested)}</td><td class="num ${C(a.realized)}">${S(a.realized)}</td><td class="num ${C(a.unrealized)}">${S(a.unrealized)}</td><td class="num ${C(a.net)}"><b>${S(a.net)}</b></td><td class="num ${C(a.return_pct)}">${a.return_pct==null?'—':S(a.return_pct)+'%'}</td><td class="num">${a.trades}</td><td class="num">${a.win_rate==null?'—':a.win_rate+'%'}</td><td class="num">${a.open}</td></tr>`).join('');
 const pos=O.length?O.map(r=>`<tr><td>${E(r.account)}</td><td><b>${E(r.sym)}</b></td><td>${E(r.dir||'')}</td><td class="num">${N(r.qty,0)}</td><td class="num">${N(r.entry)}</td><td class="num">${r.ltp==null?'—':N(r.ltp)}</td><td class="num">${N(r.invested)}</td><td class="num ${C(r.unrealized)}">${S(r.unrealized)}</td></tr>`).join(''):'<tr><td colspan="8" class="mut">Nothing is open right now - no money is invested.</td></tr>';
 const bar=sum>0?`<div style="display:flex;height:12px;border-radius:6px;overflow:hidden;margin:6px 0">${Object.entries(al).map(([k,v],i)=>`<span title="${E(k)}: ${N(v)}" style="width:${v/sum*100}%;background:${['#2FE39A','#5AA9FF','#FFB84D','#C084FC'][i%4]}"></span>`).join('')}</div><div class="mut" style="font-size:12px">${Object.entries(al).map(([k,v],i)=>`<span style="color:${['#2FE39A','#5AA9FF','#FFB84D','#C084FC'][i%4]}">■</span> ${E(k)} ₹${N(v,0)} (${N(v/sum*100,0)}%)`).join(' &nbsp; ')}</div>`:'';
 return `<div class="row" style="display:flex;flex-wrap:wrap;gap:8px;margin:8px 0">${tile('Net profit / loss (all)','₹ '+S(t.net),C(t.net))}${tile('Booked (closed trades)','₹ '+S(t.realized),C(t.realized))}${tile('Open trades right now','₹ '+S(t.unrealized),C(t.unrealized))}${tile('Money invested now','₹ '+N(t.invested,0))}${tile('Closed trades',t.trades)}${tile('Win rate',t.win_rate==null?'—':t.win_rate+'%')}</div>
 <div style="overflow:auto"><table><thead><tr><th>Strategy / account</th><th class="num">Start capital ₹</th><th class="num">Invested now ₹</th><th class="num">Booked ₹</th><th class="num">Open ₹</th><th class="num">Net ₹</th><th class="num">Return</th><th class="num">Trades</th><th class="num">Win</th><th class="num">Open</th></tr></thead><tbody>${acc}</tbody></table></div>
 <h4 style="margin:12px 0 2px">Where the money is right now</h4>${bar}
 <div style="overflow:auto"><table><thead><tr><th>Account</th><th>Symbol</th><th>Side</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Live price</th><th class="num">Invested ₹</th><th class="num">Profit / loss ₹</th></tr></thead><tbody>${pos}</tbody></table></div>`}
async function resetPaper(box){
 const ph='RESET PAPER';
 box.innerHTML=`<div style="border:1px solid #FFB84D;border-radius:10px;padding:10px;margin-top:10px"><b>Start fresh?</b> Every PAPER account goes back to zero: trades, profit/loss, open paper positions, history and charts of results. The old numbers are not deleted - they are moved to a folder called <i>archive</i> on your laptop. Real-money settings, your Shoonya login and all safety locks are not touched.<div style="margin:8px 0">Type <b>${ph}</b> to confirm: <input id="mmTxt" autocomplete="off" style="padding:6px 8px;border-radius:8px;border:1px solid #ffffff33;background:#0006;color:inherit"> <button class="btn" id="mmGo">Reset to zero</button> <button class="btn sm" id="mmNo">Cancel</button></div><div id="mmMsg" class="mut"></div></div>`;
 box.querySelector('#mmNo').onclick=()=>{box.innerHTML=''};
 box.querySelector('#mmGo').onclick=async()=>{const m=box.querySelector('#mmMsg'),v=box.querySelector('#mmTxt').value.trim();
  if(v.toUpperCase()!==ph){m.textContent='Type exactly '+ph+' to confirm.';return}
  m.textContent='Resetting...';
  try{const c=new AbortController();const to=setTimeout(()=>c.abort(),20000);
   const r=await fetch(LIVE_URL+'/paper/reset',{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body:JSON.stringify({confirm:ph}),signal:c.signal});clearTimeout(to);
   const j=await r.json().catch(()=>({}));
   if(r.ok&&j.ok){try{if(typeof toast==='function')toast('All paper trading is back to zero')}catch(e){}try{HUB.S=null}catch(e){}R.home();return}
   m.textContent=(j&&j.msg)||('Could not reset (status '+r.status+'). Restart VISION-LIVE.bat once so it has the newest version, then try again.')}
  catch(e){m.textContent='The laptop runner did not answer (closed or weak network). Check it is running, then press Reset again.'}}}
R.home=async function(){
 const r=await prev.apply(this,arguments);
 try{
  const el=document.querySelector('#s-home');if(!el)return r;
  el.querySelectorAll('.mmCard').forEach(x=>x.remove());
  const d=document.createElement('div');d.className='card mmCard';
  d.innerHTML='<h3>💰 My money - all paper accounts in one place <span class="tag PAPER">PAPER</span></h3><p class="mut">Loading from the laptop runner…</p>';
  el.insertBefore(d,el.children[1]||null);
  const L=(typeof hubFresh==='function'&&hubFresh(15000))||await laptopState();
  const P=L&&L.portfolio;
  const head='<h3 style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between"><span>💰 My money - all paper accounts in one place <span class="tag PAPER">PAPER</span></span>'+(P?'<button class="btn sm" id="mmReset">🔄 Start fresh - reset to zero</button>':'')+'</h3>';
  if(!L){d.innerHTML=head+'<p class="neg"><b>DATA UNAVAILABLE</b> - the laptop runner is not answering (closed, or the network is weak). Nothing is guessed. Start VISION-LIVE.bat or wait a moment; this card refreshes when you open Home again.</p>';return r}
  if(!P){d.innerHTML=head+'<p class="neg"><b>The runner is an older version</b> - close VISION-LIVE.bat, start it again, then refresh this page.</p>';return r}
  d.innerHTML=head+(P.reset_at?`<p class="mut" style="margin:2px 0">Counting from the last fresh start: ${E(String(P.reset_at).replace('T',' '))}. Older numbers are kept in the archive folder.</p>`:'')+view(P)+'<div id="mmBox"></div><p class="mut" style="font-size:12px">All amounts are PAPER (virtual) money with charges included. No real order is placed from this card. Prices are the live Shoonya prices when logged in.</p>';
  d.querySelector('#mmReset').onclick=()=>resetPaper(d.querySelector('#mmBox'));
 }catch(e){}
 return r};
window.MYMONEY={view};
})();
