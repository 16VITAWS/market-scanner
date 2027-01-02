/* FIBONACCI SWING (paper): confirmed 10/10 pivots, golden-zone pullbacks, trap filter, tight stops, half off at the first target.
   Everything comes from the laptop runner (real Shoonya candles). No orders are ever sent from this screen. Missing data is labelled, never estimated. */
(function(){
'use strict';
if(typeof SECTIONS==='undefined'||typeof R==='undefined')return;
SECTIONS.push(['fibswing','Fibonacci swing','🌀']);
const um=MODULES.find(m=>m[0]==='univ');if(um)um[3].push('fibswing');
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const N=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const S=x=>x==null||isNaN(x)?'—':(x>0?'+':'')+N(x);
const C=x=>x>0?'pos':x<0?'neg':'';
const pill=(k,v,c)=>`<span class="pill"><small class="mut">${k}</small><br><b class="${c||''}">${v}</b></span>`;
const TAGC={SIGNAL:'pos','IN TRADE':'pos',WAITING:'',REJECTED:'neg','NO SWING':'mut','NO DATA':'mut'};
let BT=null,BTSYM='';
function rows(F){return F.rows.map(r=>`<tr><td><b>${E(r.sym)}</b></td><td class="${TAGC[r.state]||''}"><b>${E(r.state)}</b></td><td>${E(r.reason)}${r.trap&&r.trap.tags&&r.trap.tags.length?'<div class="pos" style="font-size:11px">✔ '+E(r.trap.tags[0])+'</div>':''}</td><td>${E(r.side||'')}</td><td class="num">${N(r.close)}</td><td class="num">${N(r.adx,0)}</td><td class="num">${N(r.rsi,0)}</td><td class="num">${r.vol_ratio==null?'—':N(r.vol_ratio)+'x'}</td><td class="num">${r.zone?N(r.zone[0])+' – '+N(r.zone[1]):'—'}</td><td class="num">${r.sl?N(r.sl)+' / '+N(r.tp1)+' / '+N(r.tp2):'—'}</td></tr>`).join('')}
function opens(F){return F.open.length?F.open.map(o=>`<tr><td><b>${E(o.sym)}</b></td><td>${E(o.dir)}</td><td class="num">${o.left}/${o.qty}</td><td class="num">${N(o.entry)}</td><td class="num neg">${N(o.sl)}${o.tp1_done?' (at entry)':''}</td><td class="num">${N(o.tp1)}${o.tp1_done?' ✔':''}</td><td class="num">${N(o.tp2)}</td><td class="num">${N(o.risk_amount)}</td><td class="num">${o.risk_mult}x</td></tr>`).join(''):'<tr><td colspan="9" class="mut">No open paper position.</td></tr>'}
function closed(F){return F.closed.length?F.closed.slice().reverse().map(t=>`<tr><td>${E(String(t.closed).replace('T',' '))}</td><td><b>${E(t.sym)}</b></td><td>${E(t.dir)}</td><td class="num">${t.qty}</td><td class="num">${N(t.entry)}</td><td class="num">${N(t.exit)}</td><td>${E(t.exit_reason)}</td><td class="num">${N(t.charges)}</td><td class="num ${C(t.net)}"><b>${S(t.net)}</b></td></tr>`).join(''):'<tr><td colspan="9" class="mut">No closed paper trades yet.</td></tr>'}
function btView(){if(!BT)return '';
 if(!BT.ok)return `<p class="neg"><b>${E(BTSYM)}:</b> ${E(BT.reason)}</p>`;
 const s=BT.stats;
 return `<div class="row">${pill('Period',E(BT.from)+' → '+E(BT.to))}${pill('Candles',BT.candles)}${pill('Trades',s.trades)}${pill('Win rate',s.win_rate==null?'—':s.win_rate+'%')}${pill('Net ₹',S(s.net),C(s.net))}${pill('Profit factor',s.profit_factor==null?'—':s.profit_factor)}${pill('Max drawdown ₹',N(s.max_drawdown))}</div><p class="mut" style="font-size:12px">${E(BT.note)} Few trades means few results: judge only after many trades.</p>
 <div style="overflow:auto;max-height:260px"><table><thead><tr><th>Closed</th><th>Dir</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Exit</th><th>Why</th><th class="num">Net ₹</th></tr></thead><tbody>${BT.trades.slice(-40).reverse().map(t=>`<tr><td>${new Date(t.closed_t*1000).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',hour12:false})}</td><td>${E(t.dir)}</td><td class="num">${t.qty}</td><td class="num">${N(t.entry)}</td><td class="num">${N(t.exit)}</td><td>${E(t.exit_reason)}</td><td class="num ${C(t.net)}">${S(t.net)}</td></tr>`).join('')||'<tr><td colspan="7" class="mut">No trade on this history.</td></tr>'}</tbody></table></div>`}
R.fibswing=async function(){
 const el=$('#s-fibswing');if(!el)return;
 const paint=async()=>{if((location.hash||'').slice(1)!=='fibswing'){clearInterval(R.fibswing.t);return}
  const L=(typeof hubFresh==='function'&&hubFresh(8000))||await laptopState();const F=L&&L.fibswing;
  const keepSel=el.querySelector('#fsSym')&&el.querySelector('#fsSym').value;
  if(!L){el.innerHTML='<h1>Fibonacci swing <span class="tag PAPER">PAPER</span></h1><div class="card"><h3>Laptop runner not reachable</h3><p class="mut">DATA UNAVAILABLE. Start VISION-LIVE.bat and log in to Shoonya. Nothing is estimated.</p></div>';return}
  if(!F){el.innerHTML='<h1>Fibonacci swing <span class="tag PAPER">PAPER</span></h1><div class="card"><h3>Runner is an older version</h3><p class="mut">Close VISION-LIVE.bat and start it again: it downloads the newest runner that contains this strategy.</p></div>';return}
  const st=F.stats||{};
  el.innerHTML=`<h1>Fibonacci swing <span class="tag PAPER">PAPER</span></h1>
  <p class="sub">Trades paper money by itself on real ${F.tf}-minute Shoonya candles. Small stop-losses first: every trade risks a fixed small slice of the account, half is sold at the first target and the stop then moves to the entry price. Paper only - no real order can come from here.</p>
  <div class="card"><div class="row">${pill('Status',F.enabled?(st.paused?'AUTO-PAUSED':'ON'):'OFF',F.enabled&&!st.paused?'pos':'neg')}${pill('Account ₹',N(F.equity))}${pill('Net ₹',S(st.net),C(st.net))}${pill('Today ₹',S(st.today),C(st.today))}${pill('Trades',st.trades)}${pill('Win rate',st.win_rate==null?'—':st.win_rate+'%')}${pill('Profit factor',st.profit_factor==null?'—':st.profit_factor)}${pill('Max drawdown ₹',N(st.max_drawdown))}${pill('Risk size now',Math.round((st.risk_multiplier||1)*100)+'%',st.risk_multiplier<1?'neg':'')}${pill('Loss streak',st.loss_streak||0)}</div>
  <p class="mut" style="font-size:12px">Last scan: ${E((F.last_scan||{}).at||'never')}${(F.last_scan||{}).note?' - '+E(F.last_scan.note):''}${(F.last_scan||{}).halted?' - <b class="neg">daily loss limit reached, no new trades today</b>':''}. A decision is made only when a candle has closed. Risk shrinks by itself after losing trades (100 → 75 → 50 → 25%) and new entries pause if the last 12 trades have a profit factor below 0.8.</p></div>
  <div class="card"><h3>Open paper positions</h3><div style="overflow:auto"><table><thead><tr><th>Stock</th><th>Side</th><th class="num">Qty left</th><th class="num">Entry</th><th class="num">Stop</th><th class="num">TP1 (half)</th><th class="num">TP2</th><th class="num">Money at risk ₹</th><th class="num">Risk size</th></tr></thead><tbody>${opens(F)}</tbody></table></div></div>
  <div class="card"><h3>Every stock: what the strategy sees right now</h3><div style="overflow:auto"><table><thead><tr><th>Stock</th><th>State</th><th>Reason</th><th>Side</th><th class="num">Close</th><th class="num">ADX</th><th class="num">RSI</th><th class="num">Volume</th><th class="num">Golden zone</th><th class="num">Stop / TP1 / TP2</th></tr></thead><tbody>${rows(F)}</tbody></table></div>
  ${(F.errors||[]).length?'<p class="mut" style="font-size:12px">Notes: '+F.errors.map(E).join(' · ')+'</p>':''}</div>
  <div class="card"><h3>Replay on real history</h3><p class="mut" style="font-size:12px">Runs the same rules candle by candle on the exchange history the runner holds (needs Shoonya login). Each decision uses only candles that had already closed; entries fill at the next candle's open; costs and slippage are included.</p>
  <select id="fsSym">${F.rows.map(r=>`<option ${r.sym===(keepSel||BTSYM)?'selected':''}>${E(r.sym)}</option>`).join('')}</select> <button class="btn sm" id="fsRun">Replay</button> <span id="fsMsg" class="mut"></span><div id="fsBt">${btView()}</div></div>
  <div class="card"><h3>Closed paper trades</h3><div style="overflow:auto;max-height:320px"><table><thead><tr><th>Closed</th><th>Stock</th><th>Side</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Exit</th><th>Why</th><th class="num">Charges ₹</th><th class="num">Net ₹</th></tr></thead><tbody>${closed(F)}</tbody></table></div></div>
  <div class="card"><h3>How the rules work (and how the trap filter protects you)</h3><ul class="mut" style="font-size:13px;line-height:1.5">
  <li><b>Swing:</b> a high or low is accepted only after 10 candles on each side have closed, and only if the move is at least 1.5 × ATR. Nothing is ever changed afterwards.</li>
  <li><b>Entry:</b> price pulls back into the 50%-61.8% golden zone, then a strong candle closes back in the trend direction (body over half the candle, RSI and volume agree, price on the right side of the rising / falling EMA200, ADX 22 or more).</li>
  <li><b>Stop and targets:</b> stop just beyond the 78.6% level (minus/plus half an ATR); first target the swing end (half is sold, stop moves to entry); second target the -27.2% extension. A stop more than ${E(F.params.FS_MAX_STOP_PCT)}% away is refused. One trade per swing.</li>
  <li><b>Trap filter:</b> big players often push price through an obvious high or low to trigger retail stops and orders, then reverse. The strategy refuses an entry when a recent break of the 20-candle high/low failed (bull/bear trap) or when a recent candle shows a long rejection wick on heavy volume. A wick under a recent low that is immediately reclaimed is shown as a plus (the stop-hunt is already done).</li>
  <li><b>Honest limits:</b> losing trades will happen - the aim is that each one is small. No rule set can promise profit; judge it on many paper trades first. Candles come only from Shoonya; the strategy uses 1-hour or shorter candles (daily/weekly are not used here).</li></ul></div>`;
  const run=el.querySelector('#fsRun');
  if(run)run.onclick=async()=>{const sym=el.querySelector('#fsSym').value,m=el.querySelector('#fsMsg');BTSYM=sym;m.textContent='Replaying…';
   try{const c=new AbortController(),to=setTimeout(()=>c.abort(),60000);const r=await fetch(LIVE_URL+'/api/fib_backtest?sym='+encodeURIComponent(sym)+'&tf='+F.tf,{signal:c.signal});clearTimeout(to);BT=await r.json()}catch(e){BT={ok:false,reason:'the laptop runner did not answer'}}
   m.textContent='';el.querySelector('#fsBt').innerHTML=btView()}};
 await paint();clearInterval(R.fibswing.t);R.fibswing.t=setInterval(()=>{const a=document.activeElement;if(a&&a.id==='fsSym')return;paint()},6000)};
})();
