/* F&O DESK (paper): you choose F&O stocks, press Start, the runner trades PAPER money (default Rs 15,000, max 3 trades a day, tight stop, 1:3 target).
   The chart shows the plan, every buy/sell, VWAP, the reference candle and the big-player footprints, with the reasons in words.
   Everything comes from the laptop runner (real Shoonya data). No real order can come from here. Missing data is labelled, never estimated. */
(function(){
'use strict';
if(typeof SECTIONS==='undefined'||typeof R==='undefined')return;
SECTIONS.push(['fnodesk','One desk (auto)','🎯']);
const um=MODULES.find(m=>m[0]==='univ');if(um)um[3].push('fnodesk');
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const N=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const S=x=>x==null||isNaN(x)?'—':(x>0?'+':'')+N(x);
const C=x=>x>0?'pos':x<0?'neg':'';
const pill=(k,v,c)=>`<span class="pill"><small class="mut">${k}</small><br><b class="${c||''}">${v}</b></span>`;
const X={sel:null,q:'',sym:'',ch:null,msg:'',busy:false,F:null};
const STC={SETUP:'pos','IN TRADE':'pos',REJECTED:'neg',WATCHING:'',OBSERVING:'mut','NO SETUP':'mut','NOT SCANNED YET':'mut',TRADED:'mut',CLOSED:'',WAITING:'neg'};
const BIASC={BUY:'pos',SELL:'neg',NEUTRAL:'mut'};
const post=async(p,b)=>{const c=new AbortController(),to=setTimeout(()=>c.abort(),20000);
 try{const r=await fetch(LIVE_URL+p,{method:'POST',headers:{'X-Vision':'1','Content-Type':'application/json'},body:JSON.stringify(b||{}),signal:c.signal});return await r.json()}
 catch(e){return{ok:false,msg:'the laptop runner did not answer'}}finally{clearTimeout(to)}};
const hm=t=>new Date(t*1000).toLocaleTimeString('en-IN',{timeZone:'Asia/Kolkata',hour12:false,hour:'2-digit',minute:'2-digit'});

function picker(F){
 const max=+(F.settings||{}).FNO_MAX_PICKS||12,sel=X.sel,q=X.q.trim().toUpperCase();
 const list=(F.universe||[]).filter(s=>!q||s.includes(q)).slice(0,90);
 return `<div class="row" style="gap:6px;margin-bottom:6px">${[...sel].map(s=>`<button class="btn sm" data-del="${E(s)}" title="remove">${E(s)} ✕</button>`).join('')||'<span class="mut">No stock chosen yet - tick some below.</span>'}</div>
 <input id="fnQ" placeholder="search F&amp;O stocks (e.g. SBIN, TATA, BANK)" value="${E(X.q)}" style="width:100%;max-width:420px">
 <div class="row" style="gap:5px;margin-top:6px;max-height:170px;overflow:auto">${list.map(s=>`<button class="btn sm ${sel.has(s)?'':'grey'}" data-add="${E(s)}">${sel.has(s)?'✔ ':''}${E(s)}</button>`).join('')||'<span class="mut">no match</span>'}</div>
 <p class="mut" style="font-size:12px">${sel.size} of ${max} chosen · ${(F.universe||[]).length} F&amp;O stocks · list source: ${E(F.universe_src)}. Choose few, liquid stocks: each one needs its history loaded from Shoonya.</p>`}

function liveHtml(F,ch,L){
 const s=F.stats||{},T=F.settings||{},cap=+T.FNO_CAPITAL||15000;
 const used=(F.last_scan||{}).note?'':'';
 const rows=(F.rows||[]).map(r=>`<tr><td><b>${E(r.sym)}</b></td><td class="${STC[r.state]||''}"><b>${E(r.state)}</b></td><td class="num">${r.score==null?'—':r.score+'/100'}</td><td class="${BIASC[r.bias]||'mut'}">${E(r.bias||'—')}${r.suspicious?' ⚠':''}</td><td>${E(r.reason)}${(r.rejected||[]).slice(-2).map(x=>'<br><small class="mut">'+E(x)+'</small>').join('')}</td><td><button class="btn sm ${X.sym===r.sym?'':'grey'}" data-chart="${E(r.sym)}">chart</button></td></tr>`).join('');
 const trades=(F.trades||[]).slice().reverse().map(t=>`<tr><td>${E(String(t.closed).replace('T',' '))}</td><td><b>${E(t.sym)}</b></td><td>${E(t.dir)}</td><td class="num">${t.qty}</td><td class="num">${N(t.entry)}</td><td class="num">${N(t.exit)}</td><td>${E(t.exit_reason)}</td><td class="num">${N(t.charges)}</td><td class="num ${C(t.net)}"><b>${S(t.net)}</b></td></tr>`).join('');
 const pos=(F.positions||[]).map(p=>`<tr><td><b>${E(p.sym)}</b></td><td>${E(p.dir)}</td><td class="num">${p.qty}</td><td class="num">${N(p.entry)}</td><td class="num neg">${N(p.stop)}</td><td class="num pos">${N(p.target)}</td><td class="num">${N(p.risk_amount)}</td><td class="num">${N(p.reward_amount)}</td><td class="num">${p.score==null?'—':p.score}</td></tr>`).join('');
 const ck=F.checks||[],live=ck.filter(c=>c.live).length,hist=ck.filter(c=>c.history).length;
 const checks=`<div class="card"><h3>Is it working? (live checks)</h3>
 <ul style="line-height:1.7"><li class="${F.last_scan?'pos':'neg'}">${F.last_scan?'✔':'✘'} The strategy ran its last scan at <b>${E((F.last_scan||{}).at||'never')}</b>${(F.last_scan||{}).note?' - '+E(F.last_scan.note):''}</li>
 <li class="${ck.length&&live===ck.length?'pos':'neg'}">${ck.length&&live===ck.length?'✔':'✘'} Live exchange prices flowing for <b>${live}</b> of <b>${ck.length}</b> chosen stocks${F.sub_msg?' · '+E(F.sub_msg):''}</li>
 <li class="${ck.length&&hist===ck.length?'pos':'neg'}">${ck.length&&hist===ck.length?'✔':'✘'} Today's candle history loaded for <b>${hist}</b> of <b>${ck.length}</b> (needed for the 09:15-09:30 reference candle; needs the Shoonya login)</li>
 <li class="${F.market_dir==null?'neg':'pos'}">${F.market_dir==null?'✘':'✔'} NIFTY direction: <b>${F.market_dir==null?'unknown (no live NIFTY)':F.market_dir>0?'BULLISH':F.market_dir<0?'BEARISH':'NEUTRAL - no forced trade'}</b> ${F.nifty_chg==null?'':'('+N(F.nifty_chg)+'%)'}</li>
 <li class="${F.running?'pos':'mut'}">${F.running?'✔':'○'} Algo is <b>${F.running?'STARTED':'NOT started'}</b> ${F.running?'- it may open paper trades':'- it only watches; press Start to let it trade'}</li></ul>
 ${ck.length?`<div style="overflow:auto"><table><thead><tr><th>Stock</th><th>Price</th><th>Live?</th><th>Last tick</th><th>History</th><th class="num">5-min candles</th><th class="num">Yesterday high</th><th class="num">Yesterday low</th></tr></thead><tbody>${ck.map(c=>`<tr><td><b>${E(c.sym)}</b></td><td class="num">${N(c.price)}</td><td class="${c.live?'pos':'neg'}">${c.live?'live':'NO'}</td><td>${c.tick_age_s==null?'—':c.tick_age_s+' s ago'}</td><td class="${c.history?'pos':'neg'}">${c.history?'loaded':'missing'}</td><td class="num">${c.candles5==null?'—':c.candles5}</td><td class="num ${c.pdh==null?'neg':''}">${c.pdh==null?'missing':N(c.pdh)}</td><td class="num ${c.pdl==null?'neg':''}">${c.pdl==null?'missing':N(c.pdl)}</td></tr>`).join('')}</tbody></table></div>`:''}
 ${(F.errors||[]).length?'<p class="mut" style="font-size:12px">Notes: '+F.errors.map(E).join(' · ')+'</p>':''}</div>`;
 const ed=F.eod||{};
 const eodCard=`<div class="card"><h3>End-of-day review <span class="tag ${ed.final?'PAPER':''}">${ed.final?'FINAL':'so far today'}</span></h3><div class="row">${pill('Trades',ed.trades==null?'—':ed.trades)}${pill('Wins / losses',(ed.wins||0)+' / '+(ed.losses||0))}${pill('Net ₹',S(ed.net),C(ed.net))}${pill('Gross ₹',S(ed.gross))}${pill('Charges ₹',N(ed.charges))}${pill('Average R',ed.avg_r==null?'—':S(ed.avg_r))}${pill('Still open',ed.open_positions||0)}</div>${(ed.tips||[]).map(x=>`<div style="margin-top:8px"><b>${E(x.title)}</b><br><span class="mut">${E(x.text)}</span></div>`).join('')||'<p class="mut">Nothing to review yet.</p>'}<p class="mut" style="font-size:12px;margin-top:8px">${E(ed.note||'')}</p></div>`;
 const au=F.auto||{},PT=(L&&L.pot)||null,FS=(L&&L.fibswing)||{};
 const today=new Date().toLocaleDateString('en-CA',{timeZone:'Asia/Kolkata'});
 const fopen=(FS.open||[]).map(o=>`<tr><td>Fibonacci</td><td><b>${E(o.sym)}</b></td><td>${E(o.dir)}</td><td class="num">${o.left}</td><td class="num">${N(o.entry)}</td><td class="num neg">${N(o.sl)}</td><td class="num pos">${N(o.tp2)}</td></tr>`).join('');
 const fclosed=(FS.closed||[]).filter(t=>String(t.closed).slice(0,10)===today).map(t=>`<tr><td>${E(String(t.closed).slice(11,16))}</td><td>Fibonacci</td><td><b>${E(t.sym)}</b></td><td>${E(t.dir)}</td><td class="num">${t.qty}</td><td class="num">${N(t.entry)}</td><td class="num">${N(t.exit)}</td><td>${E(t.exit_reason)}</td><td class="num ${C(t.net)}">${S(t.net)}</td></tr>`).join('');
 const fnoOpen=(F.positions||[]).map(p=>`<tr><td>F&amp;O / 5-min</td><td><b>${E(p.sym)}</b></td><td>${E(p.dir)}</td><td class="num">${p.qty}</td><td class="num">${N(p.entry)}</td><td class="num neg">${N(p.stop)}</td><td class="num pos">${N(p.target)}</td></tr>`).join('');
 const fnoClosed=(F.trades||[]).slice().reverse().map(t=>`<tr><td>${E(String(t.closed).slice(11,16))}</td><td>F&amp;O / 5-min</td><td><b>${E(t.sym)}</b></td><td>${E(t.dir)}</td><td class="num">${t.qty}</td><td class="num">${N(t.entry)}</td><td class="num">${N(t.exit)}</td><td>${E(t.exit_reason)}</td><td class="num ${C(t.net)}">${S(t.net)}</td></tr>`).join('');
 const picks=(F.selected||[]).map(x=>`<li><b>${E(x)}</b> <span class="mut">${E((au.why||{})[x]||(au.pinned?'chosen by you':''))}</span></li>`).join('');
 const oneCard=`<div class="card"><h3>One desk: F&amp;O + 5-minute + Fibonacci, one pot, one market side ${au.on&&!au.pinned&&!au.stopped?'<span class="tag PAPER">AUTO</span>':'<span class="tag">'+(au.pinned?'YOUR LIST':au.stopped?'STOPPED':'auto off')+'</span>'}</h3>
  ${PT&&PT.on?`<div class="row">${pill('Pot ₹',N(PT.capital,0))}${pill('In open trades ₹',N(PT.invested,0))}${pill('Free ₹',N(PT.free,0))}${pill('Net today ₹',S(PT.net),C(PT.net))}${pill('Target ₹',N(PT.target,0))}${pill('Pot status',E(PT.status),PT.status==='DONE'?'pos':PT.status==='ASKING'?'neg':'')}</div>`:'<p class="mut">Pot data not available (older runner).</p>'}
  <p class="mut" style="font-size:12px">The F&amp;O desk and the 5-minute strategy are the SAME rule, so they are merged: the desk picks the F&amp;O stocks itself after the 09:20 market side (stocks already moving the same way as the market). In one-desk mode (the default) the swing, Fibonacci and option strategies stay quiet: only this desk trades, never more than your daily limit. Winners ride a climbing stop (1:2, then 1:3, ...). Change every number in Desk settings above. ${E(au.note||'')}</p>
  ${picks?`<ul style="columns:2;line-height:1.5">${picks}</ul>`:'<p class="mut">No stock picked yet - the desk waits for the 09:20 market side.</p>'}
  <div class="row"><button class="btn sm" id="fnAuto">↺ Back to AUTO choosing</button></div>
  <h4 style="margin:10px 0 2px">All open paper trades (every strategy)</h4><div style="overflow:auto"><table><thead><tr><th>Strategy</th><th>Stock</th><th>Side</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Stop</th><th class="num">Target</th></tr></thead><tbody>${fnoOpen+fopen||'<tr><td colspan="7" class="mut">Nothing open.</td></tr>'}</tbody></table></div>
  <h4 style="margin:10px 0 2px">All closed trades today (every strategy)</h4><div style="overflow:auto"><table><thead><tr><th>Time</th><th>Strategy</th><th>Stock</th><th>Side</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Exit</th><th>Why</th><th class="num">Net ₹</th></tr></thead><tbody>${fnoClosed+fclosed||'<tr><td colspan="9" class="mut">No closed trade yet today.</td></tr>'}</tbody></table></div></div>`;
 const bd=F.breadth||{};
 const tot=Math.max(1,(bd.up||0)+(bd.down||0)+(bd.flat||0));
 const sc=F.sector||{};
 const scard=`<div class="card"><h3>Sector scan (09:20) and open-interest check (09:25)</h3>${sc.sector?`<p><b class="${sc.side>0?'pos':'neg'}">${E(sc.sector)} - ${sc.side>0?'TOP GAINER sector, buy side (above yesterday high)':'TOP LOSER sector, sell side (below yesterday low)'}</b> (${sc.avg>0?'+':''}${sc.avg}%) &middot; ${E(sc.why||'')}</p><p class="mut" style="font-size:12px">${(sc.ranking||[]).map(r=>E(r.sector)+' '+(r.avg>0?'+':'')+r.avg+'%').join(' &middot; ')}</p><table><tr><th>Stock</th><th>Change</th><th>Futures OI change</th><th>Status</th></tr>${(sc.candidates||[]).map(c=>`<tr><td><b>${E(c.sym)}</b></td><td>${c.chg}%</td><td>${c.oi==null?'no OI data':(c.oi>0?'+':'')+c.oi.toFixed(1)+'%'}</td><td>${(sc.picks||[]).includes(c.sym)?'<b class="pos">PICKED</b>':'not in top '+E(String(F.settings&&F.settings.FNO_OI_TOP||5))}</td></tr>`).join('')}</table>${(sc.rejected||[]).length?`<p class="mut" style="font-size:12px">Left out: ${(sc.rejected||[]).map(r=>E(r.sym)+' ('+E(r.why)+')').join('; ')}</p>`:''}`:`<p class="mut"><b>${E(sc.status||'WAITING')}</b> - ${E(sc.note||'')}</p>`}${(sc.skipped||[]).length?`<p class="mut" style="font-size:12px">Sectors tried first but skipped: ${(sc.skipped||[]).map(k=>E(k.sector)+' ('+E(k.why)+')').join('; ')}</p>`:''}${(F.breadth_log||[]).length?`<p class="mut" style="font-size:12px">Market side re-checked every 5 min (% of F&amp;O stocks advancing): ${(F.breadth_log||[]).slice(-12).map(b=>E(b.t)+' '+b.pct_up+'%').join(' &middot; ')}${bd.flipped?' &middot; <b>SIDE CHANGED at '+E(bd.flipped_at)+'</b>':''}</p>`:''}<p class="mut" style="font-size:12px">${E(sc.note||'')} Indexes are never traded. Stock options (CE in a gainer sector, PE in a loser sector) are chosen only from these stocks.</p></div>`;
 const bcard=`<div class="card"><h3>Market side today (advances vs declines in F&amp;O stocks, taken at 09:20)</h3>${bd.locked?`<div style="display:flex;height:16px;border-radius:4px;overflow:hidden;max-width:560px;margin:6px 0"><div style="background:#1D9E75;width:${bd.up/tot*100}%"></div><div style="background:#999;width:${bd.flat/tot*100}%"></div><div style="background:#E24B4A;width:${bd.down/tot*100}%"></div></div><p><b class="${bd.side>0?'pos':bd.side<0?'neg':'mut'}">${bd.side>0?'BULLISH - only buys':bd.side<0?'BEARISH - only sells':'UNDECIDED - no trade today'}</b> &middot; ${bd.up} up, ${bd.down} down, ${bd.flat} unchanged of ${bd.counted} stocks (${bd.pct_up}% advancing) &middot; ${E(bd.note)}</p>`:`<p class="${bd.status==='DATA UNAVAILABLE'?'neg':'mut'}"><b>${E(bd.status||'WAITING')}</b> - ${E(bd.note||'')}</p>`}<p class="mut" style="font-size:12px">Side used for trades now: <b>${E(F.side_src||'NIFTY')}</b>${F.breadth_sub?' &middot; '+E(F.breadth_sub):''}. Rule: 55% or more advancing = bullish, 45% or less = bearish, in between = no trade.</p></div>`;
const sk=F.scorecard;
 const kc=sk?(sk.verdict==='WORKING ON PAPER'?'pos':sk.verdict==='NOT WORKING'?'neg':'mut'):'mut';
 const ag=(x)=>x&&x.n?`${x.n} trades &middot; ${x.wins} won${x.win_rate!=null?' ('+x.win_rate+'%)':''} &middot; net ₹${x.net} after charges${x.pf!=null?' &middot; profit factor '+x.pf:''}`:'no closed trades yet';
 const ocard=`<div class="card"><h3>Is the option strategy working? (paper scorecard)</h3>${sk?`<p><b class="${kc}">${E(sk.verdict)}</b> - ${E(sk.note)}</p><table><tr><th></th><th>Result</th></tr><tr><td>All</td><td>${ag(sk.all)}</td></tr><tr><td>Real paper trades (₹15,000 pot)</td><td>${ag(sk.real)}</td></tr><tr><td>Test book (signals the pot could not take, 1 lot each)</td><td>${ag(sk.test_book)}</td></tr></table>${(sk.days||[]).length?`<p class="mut" style="font-size:12px">By day: ${(sk.days||[]).map(d=>E(d.day)+' '+d.trades+' trades ₹'+d.net).join(' &middot; ')}</p>`:''}<p class="mut" style="font-size:12px">${E(sk.caveat)} Nothing here is real money.</p>`:'<p class="mut">The scorecard starts with the first option signal of the day.</p>'}</div>`;
 const bt=F.backtest||{};const br=bt.result;
 const bcls=(v)=>v==='EDGE ON THIS HISTORY'?'pos':(v==='NO EDGE'?'neg':'mut');
 const btcard=`<div class="card"><h3>Rule test on real past days (backtest)</h3>${br?`<p class="mut" style="font-size:12px">${E(String(br.days&&br.days.length||0))} trading days (${E((br.days||[])[0]||'')} to ${E((br.days||[]).slice(-1)[0]||'')}), ${E(String(br.stocks))} stocks, made ${E(br.made_at||'')}. ${E(br.note)}</p><div style="overflow:auto"><table><tr><th>Rule set</th><th class="num">Trades</th><th class="num">Win %</th><th class="num">Net ₹ after costs</th><th class="num">Profit factor</th><th class="num">1st half ₹</th><th class="num">2nd half ₹</th><th>Verdict</th></tr>${(br.variants||[]).map(v=>`<tr><td><b>${E(v.name)}</b><br><span class="mut" style="font-size:11px">${E(v.desc)}</span></td><td class="num">${v.n}</td><td class="num">${v.win_rate==null?'—':v.win_rate}</td><td class="num ${v.net>0?'pos':'neg'}">${v.net}</td><td class="num">${v.pf==null?'—':v.pf}</td><td class="num">${(v.first_half||{}).net}</td><td class="num">${(v.second_half||{}).net}</td><td><b class="${bcls(v.verdict)}">${E(v.verdict)}</b></td></tr>`).join('')}</table></div>`:`<p class="mut"><b>${E((bt.status||{}).state||'NOT RUN')}</b> ${E((bt.status||{}).note||'')} ${((bt.status||{}).state==='RUNNING')?(bt.status.done+' of '+bt.status.total+' history downloads'):'It runs by itself after the close (15:35) once you are logged in to Shoonya.'}</p>`}</div>`;
 return oneCard+bcard+scard+ocard+btcard+`<div class="card"><div class="row">${pill('Status',F.running?'STARTED':'NOT STARTED',F.running?'pos':'neg')}${pill('Capital ₹',N(cap,0))}${pill('Trades today',((F.stats||{}).trades||0)+' / '+(T.FNO_MAX_TRADES||3))}${pill('Net ₹',S(s.net),C(s.net))}${pill('Unrealised ₹',S(s.unrealised),C(s.unrealised))}${pill('Win rate',s.win_rate==null?'—':s.win_rate+'%')}${pill('Charges ₹',N(s.charges))}${pill('Equity ₹',N(s.equity))}</div></div>
 <div class="card"><h3>What the desk is doing with your stocks</h3><div style="overflow:auto"><table><thead><tr><th>Stock</th><th>State</th><th class="num">Score</th><th>Big players</th><th>Why / why not</th><th></th></tr></thead><tbody>${rows||'<tr><td colspan="6" class="mut">Choose stocks above and press Save.</td></tr>'}</tbody></table></div></div>
 <div class="card"><h3>Open paper positions</h3><div style="overflow:auto"><table><thead><tr><th>Stock</th><th>Side</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Stop</th><th class="num">Target</th><th class="num">Risk ₹</th><th class="num">Reward ₹</th><th class="num">Score</th></tr></thead><tbody>${pos||'<tr><td colspan="9" class="mut">No open paper position.</td></tr>'}</tbody></table></div>
 <h3>Today's closed trades</h3><div style="overflow:auto"><table><thead><tr><th>Closed</th><th>Stock</th><th>Side</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Exit</th><th>Why exit</th><th class="num">Charges ₹</th><th class="num">Net ₹</th></tr></thead><tbody>${trades||'<tr><td colspan="9" class="mut">No closed trade yet today.</td></tr>'}</tbody></table></div></div>
 <div class="card" id="fnChartCard"><h3>Chart: strategy, reasons and big players</h3><div id="fnChart">${chartHtml(ch)}</div></div>${eodCard}${checks}`}

function chartHtml(d){
 if(!X.sym)return '<p class="mut">Press "chart" on a stock above.</p>';
 if(!d)return '<p class="mut">loading '+E(X.sym)+'…</p>';
 if(d.ok===false)return '<p class="neg">'+E(d.reason)+'</p>';
 if(!d.n)return `<p class="mut"><b>${E(d.sym)}</b>: no completed 5-minute candles yet (history not loaded or market not open). Nothing is estimated.</p>`;
 const W=940,H=380,pad=46,top=10,pb=H-110,n=d.n,slots=n+3,xw=(W-pad*2)/slots,bw=Math.max(3,Math.min(16,xw*.7));
 const pos=d.position,plan=d.setup;
 const lv=[];d.candles.forEach(c=>{lv.push(c.h,c.l)});if(pos)lv.push(pos.stop,pos.target);if(d.ref)lv.push(d.ref.h,d.ref.l);if(d.pdh!=null)lv.push(d.pdh);if(d.pdl!=null)lv.push(d.pdl);d.vwap.forEach(v=>{if(v)lv.push(v)});
 let hi=Math.max(...lv),lo=Math.min(...lv);const pd=(hi-lo)*.04||.1;hi+=pd;lo-=pd;
 const y=v=>top+(hi-v)/(hi-lo)*(pb-top),x=i=>pad+(i+.5)*xw;
 const idx=ts=>{if(ts==null)return null;let k=d.candles.findIndex(c=>ts>=c.t&&ts<c.t+300);if(k<0)k=ts>=d.candles[n-1].t+300?n:0;return k};
 const vm=Math.max(...d.candles.map(c=>c.v),1);
 let svg=`<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px;background:var(--card,#0f1830);border-radius:8px">`;
 for(let g=0;g<=4;g++){const v=lo+(hi-lo)*g/4;svg+=`<line x1="${pad}" x2="${W-pad}" y1="${y(v)}" y2="${y(v)}" stroke="#26304F" stroke-width=".6"/><text x="4" y="${y(v)+3}" fill="#8d99ae" font-size="9">${N(v)}</text>`}
 const yl=(p,col,lab,dy)=>p==null?'':`<line x1="${pad}" x2="${W-pad}" y1="${y(p)}" y2="${y(p)}" stroke="${col}" stroke-dasharray="2 4" stroke-width="1.2"/><text x="${pad+2}" y="${y(p)+dy}" fill="${col}" font-size="9">${lab} ${N(p)}</text>`;
 svg+=yl(d.pdh,'#378ADD','yesterday high',-3)+yl(d.pdl,'#BA7517','yesterday low',10);
 const ri=d.ref?d.candles.findIndex(c=>c.t===d.ref.t):-1;
 if(ri>=0){svg+=`<rect x="${x(0)-xw/2}" y="${top}" width="${xw*3}" height="${pb-top}" fill="#8d99ae" opacity=".08"/><text x="${x(0)-xw/2+2}" y="${top+9}" fill="#8d99ae" font-size="9">observe 09:15-09:30</text>`;
  svg+=`<line x1="${x(ri)}" x2="${W-pad}" y1="${y(d.ref.h)}" y2="${y(d.ref.h)}" stroke="#2a9d8f" stroke-dasharray="4 3"/><line x1="${x(ri)}" x2="${W-pad}" y1="${y(d.ref.l)}" y2="${y(d.ref.l)}" stroke="#d62828" stroke-dasharray="4 3"/><text x="${W-pad-2}" y="${y(d.ref.h)-3}" fill="#2a9d8f" font-size="9" text-anchor="end">reference high ${N(d.ref.h)}: close above = buy signal</text><text x="${W-pad-2}" y="${y(d.ref.l)+10}" fill="#d62828" font-size="9" text-anchor="end">reference low ${N(d.ref.l)}: close below = sell signal</text>`}
 d.candles.forEach((c,i)=>{const up=c.c>=c.o,col=up?'#2a9d8f':'#d62828';
  svg+=`<line x1="${x(i)}" x2="${x(i)}" y1="${y(c.h)}" y2="${y(c.l)}" stroke="${col}"/><rect x="${x(i)-bw/2}" y="${y(Math.max(c.o,c.c))}" width="${bw}" height="${Math.max(1,Math.abs(y(c.o)-y(c.c)))}" fill="${col}"${i===ri?' stroke="#fff" stroke-width="1.5"':''}><title>${c.hm} O ${c.o} H ${c.h} L ${c.l} C ${c.c} Vol ${Number(c.v).toLocaleString('en-IN')}</title></rect>`;
  const vh=c.v/vm*48;svg+=`<rect x="${x(i)-bw/2}" y="${H-52-vh}" width="${bw}" height="${vh}" fill="${i===ri?'#f4a261':'#8d99ae'}" opacity=".7"/>`;
  if(i%Math.ceil(n/12)===0)svg+=`<text x="${x(i)}" y="${H-3}" fill="#8d99ae" font-size="9" text-anchor="middle">${c.hm}</text>`});
 let pts='';d.vwap.forEach((v,i)=>{if(v)pts+=(pts?' L':'M')+x(i)+' '+y(v)});if(pts)svg+=`<path d="${pts}" fill="none" stroke="#e9c46a" stroke-width="1.5"/><text x="${pad+2}" y="${top+20}" fill="#e9c46a" font-size="9">— VWAP (average price paid today)</text>`;
 const hl=(p,col,lab,dash)=>`<line x1="${pad}" x2="${W-pad}" y1="${y(p)}" y2="${y(p)}" stroke="${col}" stroke-width="1.4"${dash?' stroke-dasharray="6 4"':''}/><text x="${W-pad-2}" y="${y(p)-3}" fill="${col}" font-size="10" text-anchor="end" font-weight="700">${lab} ${N(p)}</text>`;
 if(pos){svg+=hl(pos.entry,'#4ea8ff','ENTRY')+hl(pos.stop,'#ff5d5d',pos.locked_r!=null?'LOCKED STOP '+pos.locked_r+'R':'STOP (loss limit)')+hl(pos.target,'#3ddc97',pos.trail?'NEXT LEVEL':'TARGET')}
 else if(plan&&d.state==='SETUP'){svg+=hl(plan.entry,'#4ea8ff','PLAN entry',1)+hl(plan.stop,'#ff5d5d','stop',1)+hl(plan.t['1:3']||plan.t[Object.keys(plan.t)[1]],'#3ddc97','target',1)}
 const mark=(ts,p,lab,col,up,tt)=>{const i=idx(ts);if(i==null)return '';const cx=x(i),cy=y(p),s=up?`${cx},${cy+2} ${cx-6},${cy+13} ${cx+6},${cy+13}`:`${cx},${cy-2} ${cx-6},${cy-13} ${cx+6},${cy-13}`;return `<polygon points="${s}" fill="${col}" stroke="#fff" stroke-width=".8"><title>${E(tt)}</title></polygon><text x="${cx}" y="${up?cy+25:cy-16}" fill="${col}" font-size="10" font-weight="800" text-anchor="middle">${lab}</text>`};
 (d.trades||[]).forEach(t=>{const L=t.dir==='LONG';svg+=mark(t.opened_t,t.entry,L?'BUY':'SELL SHORT',L?'#3ddc97':'#ff5d5d',L,`${L?'Bought':'Sold short'} ${t.qty} @ ${t.entry}`)+mark(t.closed_t,t.exit,(t.exit_reason==='TARGET'?'TARGET ':t.exit_reason+' ')+S(t.net),t.net>=0?'#3ddc97':'#ff5d5d',!L,`Exit ${t.exit_reason} @ ${t.exit}: ${S(t.net)}`)});
 (d.others||[]).forEach(t=>{const L=t.dir==='LONG',col=t.strategy==='Fibonacci'?'#c084fc':'#4ea8ff';svg+=mark(t.opened_t,t.entry,t.strategy.toUpperCase()+(L?' BUY':' SELL'),col,L,`${t.strategy}: ${L?'bought':'sold short'} ${t.qty} @ ${t.entry}`);if(t.closed_t&&t.exit!=null)svg+=mark(t.closed_t,t.exit,t.strategy+' exit '+S(t.net),t.net>=0?'#3ddc97':'#ff5d5d',!L,`${t.strategy} exit ${t.why} @ ${t.exit}: ${S(t.net)}`)});
 if(pos){const L=pos.dir==='LONG';svg+=mark(pos.opened_t,pos.entry,L?'BUY':'SELL SHORT','#4ea8ff',L,`${L?'Bought':'Sold short'} ${pos.qty} @ ${pos.entry} - open now`)}
 (d.smart.events||[]).forEach(e=>{const i=idx(e.t);if(i==null||i>=n)return;const col=e.side==='BUY'?'#3ddc97':e.side==='SELL'?'#ff5d5d':'#c9d3e0',lab=e.kind.startsWith('ABS')?'A':e.side==='BUY'?'B':e.side==='SELL'?'S':'?';
  svg+=`<circle cx="${x(i)}" cy="${H-62}" r="6" fill="${col}"><title>${e.hm} ${E(e.kind)}: ${E(e.note)}</title></circle><text x="${x(i)}" y="${H-59}" font-size="8" font-weight="800" text-anchor="middle" fill="#0b1220">${lab}</text>`});
 svg+=`<text x="${pad}" y="${H-64}" fill="#8d99ae" font-size="9" text-anchor="start"></text></svg>`;
 const q=d.quote||{};
 const parts=d.score_parts?Object.entries(d.score_parts).map(([k,v])=>`<tr><td>${E(k)}</td><td class="num ${C(v)}">${v>0?'+':''}${v}</td></tr>`).join(''):'';
 const ev=(d.smart.events||[]).slice().reverse().slice(0,12).map(e=>`<tr><td>${e.hm}</td><td class="${BIASC[e.side]||''}"><b>${E(e.kind)}</b></td><td class="num">${e.ratio}x</td><td>${E(e.note)}</td></tr>`).join('');
 const tr=(d.trades||[]).map(t=>`<li>${hm(t.opened_t)} ${t.dir==='LONG'?'bought':'sold short'} ${t.qty} @ ${N(t.entry)} → ${hm(t.closed_t)} ${E(t.exit_reason)} @ ${N(t.exit)} = <b class="${C(t.net)}">${S(t.net)}</b></li>`).join('');
 return `<div class="row"><b>${E(d.sym)}</b>${pill('Price',N(q.p))}${pill('Live',q.live?'yes':'NO',q.live?'pos':'neg')}${pill('State',E(d.state||'—'),STC[d.state]||'')}${pill('Score',d.score==null?'—':d.score+'/100')}${pill('Big players',E(d.smart.bias),BIASC[d.smart.bias])}${pill('Market side',d.breadth&&d.breadth.locked?(d.breadth.side>0?'BULLISH':d.breadth.side<0?'BEARISH':'UNDECIDED'):E(d.side_src||'NIFTY'),d.breadth&&d.breadth.locked?(d.breadth.side>0?'pos':d.breadth.side<0?'neg':'mut'):'mut')}${pill('Yesterday H/L',d.pdh==null?'missing':N(d.pdh)+' / '+N(d.pdl),d.pdh==null?'neg':'')}${pill('Candles',d.n)}</div>${svg}
 <p class="mut" style="font-size:12px">Candles = 5 minutes (completed only). Yellow line = VWAP. Dashed green/red = reference candle (the quietest of the first three) high/low. Dotted blue/orange = yesterday's high/low. Triangles = your paper buys/sells. Circles under the chart = big-player footprints (B buying, S selling, A absorption); hover for details. Bars = volume.</p>
 <div class="grid g2"><div><h3>Why this stock / what the desk thinks</h3>${(d.why||[]).length?'<ol style="line-height:1.5">'+d.why.map(w=>`<li>${E(w)}</li>`).join('')+'</ol>':`<p>${E(d.reason||'')}</p>`}
  ${(d.rejected||[]).length?'<p class="mut" style="font-size:12px"><b>Rejected candidates:</b><br>'+d.rejected.map(E).join('<br>')+'</p>':''}
  ${parts?`<table><thead><tr><th>Score part</th><th class="num">Points</th></tr></thead><tbody>${parts}</tbody></table>`:''}
  ${tr?'<h3>Your paper buys and sells on this stock</h3><ul>'+tr+'</ul>':''}</div>
  <div><h3>Big-player activity <small class="mut">(inferred)</small></h3><p class="${BIASC[d.smart.bias]||''}"><b>${E(d.smart.text)}</b></p>
  ${ev?`<table><thead><tr><th>Time</th><th>Kind</th><th class="num">Volume</th><th>Meaning</th></tr></thead><tbody>${ev}</tbody></table>`:'<p class="mut">No 2.5x volume spike today - nothing unusual to report.</p>'}
  <p class="mut" style="font-size:12px">${E(d.note)}</p></div></div>`}

async function loadChart(){if(!X.sym)return;try{const r=await fetch(LIVE_URL+'/api/fno_chart?sym='+encodeURIComponent(X.sym));X.ch=await r.json()}catch(e){X.ch={ok:false,reason:'DATA UNAVAILABLE - runner not reachable.'}}}

R.fnodesk=async function(){
 const el=$('#s-fnodesk');if(!el)return;
 const wire=()=>{
  $$('[data-add]',el).forEach(b=>b.onclick=()=>{const s=b.dataset.add,F=X.F||{},max=+(F.settings||{}).FNO_MAX_PICKS||12;if(X.sel.has(s))X.sel.delete(s);else if(X.sel.size<max)X.sel.add(s);else X.msg='You can choose at most '+max+' stocks.';drawPicker()});
  $$('[data-del]',el).forEach(b=>b.onclick=()=>{X.sel.delete(b.dataset.del);drawPicker()});
  const q=$('#fnQ',el);if(q)q.oninput=e=>{X.q=e.target.value;const p=e.target.selectionStart;drawPicker();const n=$('#fnQ',el);n.focus();n.setSelectionRange(p,p)};
 };
 const drawPicker=()=>{const F=X.F;if(!F)return;$('#fnPick',el).innerHTML=picker(F);$('#fnMsg',el).textContent=X.msg;wire()};
 const wireLive=()=>{$$('[data-chart]',el).forEach(b=>b.onclick=async()=>{X.sym=b.dataset.chart;X.ch=null;$('#fnChart',el).innerHTML=chartHtml(null);await loadChart();$('#fnChart',el).innerHTML=chartHtml(X.ch);$('#fnChartCard',el).scrollIntoView({behavior:'smooth'})})};
 if(!$('#fnPick',el)){
  el.innerHTML=`<style>.pos{color:#2a9d8f}.neg{color:#d62828}</style><h1>One desk <span class="tag PAPER">PAPER</span></h1><p class="sub">F&amp;O, 5-minute and Fibonacci in one place: one ₹15,000 pot, one market side, one chart. The desk chooses and starts by itself after 09:20; you can still pin your own stocks below.</p>
  <div id="deskSet"></div>
  <div id="fnRules"></div>
  <div class="card"><h3>Optional: pin your own F&amp;O stocks (switches auto-choosing off for today)</h3><div id="fnPick"><p class="mut">loading…</p></div>
  <div class="row" style="margin-top:8px"><button class="btn" id="fnSave">Save selection</button><button class="btn" id="fnStart">▶ Start algo (paper)</button><button class="btn sm grey" id="fnStop">■ Stop (no new trades)</button><span id="fnMsg" class="mut"></span></div></div>
  <div id="fnLive"></div>`;
  $('#fnSave',el).onclick=async()=>{X.msg='saving…';drawPicker();const r=await post('/fno/select',{symbols:[...X.sel]});X.msg=r.msg||'';drawPicker();paint(false)};
  $('#fnStart',el).onclick=async()=>{X.msg='starting…';drawPicker();let r=await post('/fno/select',{symbols:[...X.sel]});if(r.ok)r=await post('/fno/start',{});X.msg=r.msg||'';drawPicker();paint(true)};
  $('#fnStop',el).onclick=async()=>{const r=await post('/fno/stop',{});X.msg=r.msg||'';drawPicker();paint(true)};
 }
 const paint=async(force)=>{if((location.hash||'').slice(1)!=='fnodesk'){clearInterval(R.fnodesk.t);return}
  const L=(typeof hubFresh==='function'&&hubFresh(8000))||await laptopState();const F=L&&L.fnodesk;
  if(!L){$('#fnLive',el).innerHTML='<div class="card"><h3>Laptop runner not reachable</h3><p class="mut">DATA UNAVAILABLE. Start VISION-LIVE.bat and log in to Shoonya. Nothing is estimated.</p></div>';return}
  if(!F){$('#fnLive',el).innerHTML='<div class="card"><h3>Runner is an older version</h3><p class="mut">Close VISION-LIVE.bat and start it again: it downloads the newest runner that contains the F&amp;O desk.</p></div>';return}
  const first=!X.F;X.F=F;if(X.sel==null||(first&&force))X.sel=new Set(F.selected||[]);
  if(X.sym)await loadChart();
  $('#fnRules',el).innerHTML=`<div class="card"><h3>Your rules (enforced by the program)</h3><ul class="mut" style="line-height:1.6">${(F.rules||[]).map(r=>'<li>'+E(r)+'</li>').join('')}</ul><p class="mut" style="font-size:12px">${E(F.note)}</p></div>`;
  if(!$('#fnQ',el)||force)drawPicker();else{$('#fnMsg',el).textContent=X.msg}
  $('#fnLive',el).innerHTML=liveHtml(F,X.ch,L);wireLive();if(window.deskSettings)window.deskSettings($('#deskSet',el));const ab=$('#fnAuto',el);if(ab)ab.onclick=async()=>{const r=await post('/fno/auto',{});X.msg=r.msg||'';X.sel=null;paint(true)}};
 await paint(true);clearInterval(R.fnodesk.t);R.fnodesk.t=setInterval(()=>{const a=document.activeElement;if(a&&a.id==='fnQ')return;paint(false)},6000)};
})();
