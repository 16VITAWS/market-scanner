/* INTRADAY 5-MIN: opening low-volume breakout (paper, from the laptop runner) - cockpit numbers, every symbol's reason, 5-minute candles with
   candle-by-candle replay. Read-only: no orders. Anything the runner cannot supply is labelled UNAVAILABLE. */
(function(){
'use strict';
SECTIONS.push(['intraday','Intraday 5-min','⏱️']);
const um=MODULES.find(m=>m[0]==='univ');if(um)um[3].push('intraday');
const n2=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const cl=v=>v>0?'pos':v<0?'neg':'';
const X={sym:'',cd:null,upto:null,timer:null,speed:1};
function stat(k,v,c){return `<div class="pill"><small class="mut">${k}</small><br><b class="${c||''}">${v}</b></div>`}
function view(L){
 const lv=L&&L.lowvol;
 if(!L)return '<div class="card"><h3>Laptop runner not reachable</h3><p class="mut">DATA UNAVAILABLE. Start 16VITAWS LIVE on the laptop (VISION-LIVE.bat) and log in to Shoonya once for the day. Nothing is estimated here.</p></div>';
 if(!lv)return '<div class="card"><h3>Runner is an older version</h3><p class="mut">Restart VISION-LIVE.bat: it downloads the newest runner, which contains this strategy.</p></div>';
 const s=lv.stats||{},b=lv.symbols||[];
 const dir=lv.market_dir==null?'unknown (no live NIFTY)':lv.market_dir>0?'BULLISH':lv.market_dir<0?'BEARISH':'NEUTRAL (no forced trade)';
 return `<div class="card"><h3>${lv.strategy} <span class="tag PAPER">PAPER</span></h3>
 <div class="row"><span class="pill">Day ${lv.day}</span><span class="pill">Market: <b>${dir}</b> ${lv.nifty_chg==null?'':'('+n2(lv.nifty_chg)+'% NIFTY)'}</span><span class="pill">Last scan: ${(lv.last_scan||{}).at||'never'}${(lv.last_scan||{}).note?' - '+lv.last_scan.note:''}</span><span class="pill">Symbols: ${lv.universe} · history loaded: ${lv.history_symbols}</span></div>
 <div class="row">${stat('Trades',s.trades)}${stat('Win rate',s.win_rate==null?'—':s.win_rate+'%')}${stat('Gross profit',n2(s.gross_profit),'pos')}${stat('Gross loss',n2(s.gross_loss),'neg')}${stat('Charges',n2(s.charges))}${stat('Net P&amp;L',n2(s.net),cl(s.net))}${stat('Unrealised',n2(s.unrealised),cl(s.unrealised))}${stat('Max drawdown',n2(s.max_drawdown_pct)+'%')}${stat('Avg R multiple',s.avg_rr==null?'—':n2(s.avg_rr))}</div>
 <div class="row">${stat('Bullish trades',(s.bullish||{}).trades+' · net '+n2((s.bullish||{}).net),cl((s.bullish||{}).net))}${stat('Bearish trades',(s.bearish||{}).trades+' · net '+n2((s.bearish||{}).net),cl((s.bearish||{}).net))}${stat('Account equity',n2(s.equity))}</div>
 <p class="mut">${lv.note||''} Rules: first three 5-min candles (09:15-09:30) observe only; lowest-volume one is the reference; a later candle must CLOSE beyond its high (bullish) / low (bearish) in the market's direction with volume at least the opening average; stop = opposite extreme incl. wick; targets 1:2 / 1:3 / 1:4; entries until ${(lv.settings||{}).LV_CUTOFF}.</p>
 ${(lv.errors||[]).length?`<p class="hl-warn">Feed notes: ${lv.errors.map(esc).join(' · ')}</p>`:''}</div>
 <div class="card"><h3>Open positions</h3>${(lv.positions||[]).length?`<div class="tbl"><table><tr><th>Symbol</th><th>Side</th><th>Qty</th><th>Entry</th><th>Stop</th><th>Target 1:${(lv.positions[0]||{}).rr}</th><th>Risk</th><th>Reward</th><th>Why</th></tr>${lv.positions.map(p=>`<tr><td><b>${esc(p.sym)}</b></td><td>${p.dir}</td><td>${p.qty}</td><td>${n2(p.entry)}</td><td>${n2(p.stop)}</td><td>${n2(p.target)}</td><td>${n2(p.risk_amount)}</td><td>${n2(p.reward_amount)}</td><td>${esc(p.reason)}</td></tr>`).join('')}</table></div>`:'<p class="mut">None.</p>'}
 <h3>Closed today</h3>${(lv.trades||[]).length?`<div class="tbl"><table><tr><th>Symbol</th><th>Side</th><th>Entry</th><th>Exit</th><th>Why exit</th><th>Gross</th><th>Charges</th><th>Net</th></tr>${lv.trades.map(t=>`<tr><td>${esc(t.sym)}</td><td>${t.dir}</td><td>${n2(t.entry)}</td><td>${n2(t.exit)}</td><td>${t.exit_reason}</td><td class="${cl(t.gross)}">${n2(t.gross)}</td><td>${n2(t.charges)}</td><td class="${cl(t.net)}">${n2(t.net)}</td></tr>`).join('')}</table></div>`:'<p class="mut">No closed trades yet today.</p>'}</div>
 <div class="card"><h3>Every symbol - status and the reason</h3><div class="tbl"><table><tr><th>Symbol</th><th>Status</th><th>Reference candle</th><th>Reason / rejected candidates</th><th></th></tr>
 ${b.map(r=>`<tr><td><b>${esc(r.sym)}</b></td><td>${r.state||'—'}</td><td>${r.ref?`${n2(r.ref.l)} - ${n2(r.ref.h)} · vol ${Number(r.ref.v).toLocaleString('en-IN')}`:'—'}</td><td>${esc(r.reason||'')}${(r.rejected||[]).map(x=>'<br><small class="mut">'+esc(x)+'</small>').join('')}</td><td><button class="btn sm grey" data-chart="${esc(r.sym)}">chart</button></td></tr>`).join('')||'<tr><td colspan="5" class="mut">Nothing scanned yet - the runner scans while NSE is open.</td></tr>'}</table></div></div>
 <div class="card"><h3>5-minute chart & candle-by-candle replay</h3><div id="ixChart"><p class="mut">Pick a symbol with its "chart" button.</p></div></div>`}
async function loadCandles(sym){
 X.sym=sym;X.upto=null;clearInterval(X.timer);const el=$('#ixChart');if(!el)return;el.innerHTML='<p class="mut">loading…</p>';
 try{const r=await fetch(LIVE_URL+'/api/candles?sym='+encodeURIComponent(sym)+'&iv=5');X.cd=await r.json()}catch(e){el.innerHTML='<p class="mut">DATA UNAVAILABLE - runner not reachable.</p>';return}
 draw()}
function draw(){
 const el=$('#ixChart'),d=X.cd;if(!el)return;
 if(!d||!d.n){el.innerHTML=`<p class="mut"><b>${esc(X.sym)}</b>: no completed 5-minute candles (${esc((d||{}).source||'')}). Nothing is estimated.</p>`;return}
 const n=X.upto==null?d.n:Math.min(X.upto,d.n),W=900,H=300,pad=40,bw=Math.max(3,Math.min(18,(W-pad*2)/d.n*.7));
 const fa=window.FIB&&X.fib!==false?FIB.analyse(d,n):null;
 const hs=d.h.slice(0,n),ls=d.l.slice(0,n);let hi=Math.max(...hs),lo=Math.min(...ls);if(fa&&fa.ok){const nb=[...fa.above.slice(0,2),...fa.below.slice(0,2)].map(q=>q.p),r0=hi-lo||1;hi=Math.max(hi,...nb.filter(p=>p>hi&&p<hi+r0*.6));lo=Math.min(lo,...nb.filter(p=>p<lo&&p>lo-r0*.6))}const y=v=>10+(hi-v)/(hi-lo||1)*(H-70),x=i=>pad+(i+.5)*(W-pad*2)/d.n;
 const vm=Math.max(...d.v.slice(0,n),1);
 // reference candle = lowest volume of the first three (only once those exist)
 let ref=-1;if(n>=3){ref=0;for(let i=1;i<3;i++)if(d.v[i]<d.v[ref])ref=i}
 let svg=`<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px">`;
 if(ref>=0){svg+=`<line x1="${pad}" x2="${W-pad}" y1="${y(d.h[ref])}" y2="${y(d.h[ref])}" stroke="#2a9d8f" stroke-dasharray="4 3"/><line x1="${pad}" x2="${W-pad}" y1="${y(d.l[ref])}" y2="${y(d.l[ref])}" stroke="#d62828" stroke-dasharray="4 3"/>`}
 for(let i=0;i<n;i++){const up=d.c[i]>=d.o[i],c=up?'#2a9d8f':'#d62828';
  svg+=`<line x1="${x(i)}" x2="${x(i)}" y1="${y(d.h[i])}" y2="${y(d.l[i])}" stroke="${c}"/><rect x="${x(i)-bw/2}" y="${y(Math.max(d.o[i],d.c[i]))}" width="${bw}" height="${Math.max(1,Math.abs(y(d.o[i])-y(d.c[i])))}" fill="${c}"${i===ref?' stroke="#000" stroke-width="2"':''}><title>${d.d[i].slice(11,16)} O ${d.o[i]} H ${d.h[i]} L ${d.l[i]} C ${d.c[i]} Vol ${Number(d.v[i]).toLocaleString('en-IN')}</title></rect>`;
  svg+=`<rect x="${x(i)-bw/2}" y="${H-5-d.v[i]/vm*50}" width="${bw}" height="${d.v[i]/vm*50}" fill="${i===ref?'#f4a261':'#8d99ae'}"/>`}
 if(fa&&fa.ok)svg+=FIB.lines(fa,y,pad,W-pad,[lo,hi]);
 svg+='</svg>';
 const k=n-1,e=d.vmiss&&d.vmiss[k];
 el.innerHTML=`<div class="row"><b>${esc(X.sym)}</b><span class="pill">${d.date} · ${d.n} completed candles</span><span class="pill">${esc(d.source)}</span></div>${svg}
 <p class="mut">Dashed lines = reference candle high/low (lowest volume of the first three, outlined). Bars below = exact exchange volume (orange = reference). Hover a candle for OHLC.</p>
 <label class="mut"><input type="checkbox" id="ixFib" ${X.fib===false?'':'checked'}> Auto Fibonacci + support/resistance (uses only the candles shown)</label>${window.FIB&&X.fib!==false?FIB.table(fa):''}
 <div class="row"><button class="btn sm grey" id="ixRs">⏮ start</button><button class="btn sm grey" id="ixPv">‹</button><button class="btn sm" id="ixPl">▶ play</button><button class="btn sm grey" id="ixNx">›</button><button class="btn sm grey" id="ixEn">⏭ end</button>
 <select id="ixSp"><option value="1">1×</option><option value="2">2×</option><option value="5">5×</option><option value="10">10×</option></select><span class="pill">Showing ${n} of ${d.n} · later candles hidden</span></div>
 ${k>=0?`<p>Candle <b>${d.d[k].slice(11,16)}</b>: O ${d.o[k]} H ${d.h[k]} L ${d.l[k]} C ${d.c[k]} · volume ${e?'UNAVAILABLE':Number(d.v[k]).toLocaleString('en-IN')} · ${d.c[k]>=d.o[k]?'bullish':'bearish'} body ${n2(Math.abs(d.c[k]-d.o[k]))}, upper wick ${n2(d.h[k]-Math.max(d.o[k],d.c[k]))}, lower wick ${n2(Math.min(d.o[k],d.c[k])-d.l[k])}${ref>=0&&k>2?` · ${d.c[k]>d.h[ref]?'<b class="hl-ok">closed ABOVE the reference high</b>':d.c[k]<d.l[ref]?'<b class="hl-bad">closed BELOW the reference low</b>':d.h[k]>d.h[ref]||d.l[k]<d.l[ref]?'pierced the reference level but closed inside (false-breakout risk)':'inside the reference range'}`:''}</p>`:''}`;
 $('#ixFib').onchange=e=>{X.fib=e.target.checked;draw()};
 const go=u=>{X.upto=Math.max(1,Math.min(d.n,u));draw()};
 $('#ixRs').onclick=()=>{clearInterval(X.timer);go(1)};$('#ixEn').onclick=()=>{clearInterval(X.timer);X.upto=null;draw()};
 $('#ixPv').onclick=()=>go((X.upto==null?d.n:X.upto)-1);$('#ixNx').onclick=()=>go((X.upto==null?d.n:X.upto)+1);
 $('#ixSp').value=String(X.speed);$('#ixSp').onchange=e=>{X.speed=+e.target.value;if(X.timer){clearInterval(X.timer);play()}};
 const play=()=>{clearInterval(X.timer);if(X.upto==null||X.upto>=d.n)X.upto=1;draw2();X.timer=setInterval(()=>{if(X.upto>=d.n){clearInterval(X.timer);return}X.upto++;draw2()},1000/X.speed)};
 const draw2=()=>{const t=X.timer;draw();X.timer=t};
 $('#ixPl').onclick=play}

// ---- Binance public market data (spot, read-only, fetched by your browser; no key, no account, no orders)
const BN={pairs:['BTCUSDT','ETHUSDT','BNBUSDT','SOLUSDT','XRPUSDT','DOGEUSDT'],rows:null,err:null};
async function bnLoad(){try{const u='https://data-api.binance.vision/api/v3/ticker/24hr?symbols='+encodeURIComponent(JSON.stringify(BN.pairs));const r=await fetch(u);if(!r.ok)throw new Error('HTTP '+r.status);BN.rows=await r.json();if(!Array.isArray(BN.rows))throw new Error('unexpected reply');BN.err=null}catch(e){BN.rows=null;BN.err=String(e.message||e)}}
function bnHtml(){return `<div class="card"><h3>Binance spot (public data) <span class="tag PAPER">READ-ONLY</span></h3>${BN.rows?`<div class="tbl"><table><tr><th>Pair</th><th>Last</th><th>24h %</th><th>High</th><th>Low</th><th>Volume</th><th>Range position</th></tr>${BN.rows.map(r=>{const p=(+r.lastPrice-+r.lowPrice)/((+r.highPrice-+r.lowPrice)||1);return `<tr><td><b>${esc(r.symbol)}</b></td><td>${n2(+r.lastPrice)}</td><td class="${cl(+r.priceChangePercent)}">${n2(+r.priceChangePercent)}%</td><td>${n2(+r.highPrice)}</td><td>${n2(+r.lowPrice)}</td><td>${n2(+r.volume,0)}</td><td>${n2(p*100,0)}% of day range</td></tr>`}).join('')}</table></div><p class="mut">Source: Binance public API, fetched live by this browser. No Binance account, key or order is involved; futures data and Binance paper trading are not on this screen.</p>`:`<p class="mut"><b>DATA UNAVAILABLE</b> - Binance's public API did not answer (${esc(BN.err||'not loaded')}). Binance blocks some countries/networks. Nothing is estimated.</p>`}</div>`}

function bnLinkHtml(L){const b=L&&L.binance;
 const body=!L?'<p class="mut">Laptop runner not reachable - DATA UNAVAILABLE.</p>':!b?'<p class="mut">Restart VISION-LIVE.bat to get the Binance connector.</p>':
 b.connected?`<div class="row"><span class="pill">Key <b>${esc(b.key)}</b></span><span class="pill">${esc(b.permissions)}</span><span class="pill">Trading: <b>${esc(b.trading)}</b></span></div>${b.balances&&b.balances.assets?`<div class="tbl"><table><tr><th>Asset</th><th>Free</th><th>Locked</th></tr>${b.balances.assets.map(a=>`<tr><td>${esc(a.asset)}</td><td>${n2(a.free,6)}</td><td>${n2(a.locked,6)}</td></tr>`).join('')||'<tr><td colspan=3 class="mut">No balances</td></tr>'}</table></div>`:`<p class="mut">Balances: ${esc((b.balances||{}).error||'loading')}</p>`}`:'<p class="mut">Not connected.</p>';
 return `<div class="card"><h3>Binance account link (read-only)</h3>${body}<p><a class="btn sm" target="_blank" href="${LIVE_URL}/binance">Connect / change key on this laptop</a></p><p class="mut">Your secret is typed only on the laptop's own page (127.0.0.1) and saved only on this laptop, never on GitHub or this website. The key is accepted only if Binance says it is Read-only; keys that can trade or withdraw are refused. Binance trading is locked: no order function exists.</p></div>`}
R.intraday=async function(){
 const el=$('#s-intraday');if(!el)return;
 const css='<style>.pos{color:#2a9d8f}.neg{color:#d62828}</style>';
 const paint=async()=>{const L=hubFresh()||await laptopState();if((location.hash||'').slice(1)!=='intraday'){clearInterval(R.intraday.t);return}
  if($('#ixChart')&&X.cd&&document.activeElement&&document.activeElement.closest&&document.activeElement.closest('#ixChart'))return;
  const keep=X.cd;el.innerHTML=css+'<h1>Intraday 5-min <span class="tag PAPER">PAPER</span> <span class="tag">DEFAULT STRATEGY</span></h1><p class="sub">This is the default intraday strategy: it trades paper money by itself on live exchange ticks and the other algorithm waits for it on the same stocks. No order can leave this page.</p>'+view(L)+bnLinkHtml(L)+bnHtml();X.cd=keep;if(keep)draw();
  $$('[data-chart]',el).forEach(b=>b.onclick=()=>loadCandles(b.dataset.chart))};
 await bnLoad();await paint();setInterval(()=>{if((location.hash||'').slice(1)==='intraday')bnLoad()},30000);clearInterval(R.intraday.t);R.intraday.t=setInterval(()=>{if(!X.timer)paint()},5000)};
})();
