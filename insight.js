/* STRATEGY HEALTH + CANDLE ANALYSIS + live market-state fix. Read-only: no orders, no broker link.
   Every number is computed from files the engine wrote or from candles you open; anything missing is labelled UNAVAILABLE. */
(function(){
'use strict';
SECTIONS.push(['health','Strategy Health','🩺'],['candle','Candle Analysis','🕯️']);
const um=MODULES.find(m=>m[0]==='univ');if(um)um[3].push('health','candle');
const num=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const ageTxt=ms=>{if(ms==null||isNaN(ms))return '—';const m=Math.round(ms/60000);return m<90?m+' min':m<2880?(m/60).toFixed(1)+' h':(m/1440).toFixed(1)+' days'};
const css='<style>.hl-ok{color:#2FE39A}.hl-bad{color:#FF5C7A}.hl-warn{color:#FFC857}.hl-box{border-left:3px solid #FFC857;padding:6px 10px;margin:6px 0;background:#101a2c}.cd-svg{width:100%;height:300px;background:#0B1424;border-radius:8px;cursor:pointer}</style>';

/* ---- 1. market state must follow the clock, not a snapshot written at 03:22 ---- */
const CALMAP={NSE:'NSE',US:'US',UK:'LSE',EU:'XET',JP:'TSE',HK:'HKEX',SG:'SGX',AU:'ASX'};
function fixCalendar(){try{const c=API.calendar&&API.calendar.markets;if(!c||!window.GLOBALMKT)return;const now=new Date();let ch=false;
 Object.keys(CALMAP).forEach(k=>{const m=c[k];const e=GLOBALMKT.EX.find(x=>x.id===CALMAP[k]);if(!m||!e)return;
  if(m.live_computed&&now-m.live_computed<20000)return;
  const s=GLOBALMKT.status(e,now);let st=s.s==='OPEN'?'OPEN':s.s==='PRE-MARKET'?'PRE':s.s==='POST-MARKET'?'POST':'CLOSED';
  const holiday=/holiday/i.test(m.reason||'')&&String(m.local_time||'').slice(0,10)===s.l.date;   // a holiday the engine knew about stays closed
  if(holiday)st='CLOSED';
  if(m.state!==st){m.snapshot_state=m.state;m.state=st;ch=true}
  m.local_time=s.l.date+' '+s.l.hm;m.live_computed=+now});
 if(ch&&typeof badges==='function')badges()}catch(e){}}
setInterval(fixCalendar,15000);setTimeout(fixCalendar,1500);setTimeout(fixCalendar,5000);

/* ---- 2. STRATEGY HEALTH ---- */
async function runner(){try{const L=(typeof hubFresh==='function'&&hubFresh())||(typeof laptopState==='function'&&await Promise.race([laptopState(),new Promise(r=>setTimeout(()=>r(null),3500))]));return L||null}catch(e){return null}}
function fileRows(){const out=[];Object.keys(API).forEach(k=>{const v=API[k];if(v&&typeof v==='object'&&!Array.isArray(v)){const g=v.generated_at||v.as_of||v.computed_at;if(g){const t=Date.parse(g.length===10?g+'T00:00:00+05:30':g);out.push({k,g,age:isNaN(t)?null:Date.now()-t,av:v.available})}}});return out.sort((a,b)=>(b.age||0)-(a.age||0))}
function sigBlock(name,S){if(!S)return `<tr><td><b>${name}</b></td><td colspan="5"><span class="hl-bad">DATA UNAVAILABLE</span> - file not loaded</td></tr>`;
 const b=(S.buys||[]).length,s=(S.sells||[]).length,bl=S.blocked||[],g=Date.parse(S.generated_at||'');
 const why=b+s>0?`${b} buy / ${s} exit signal(s) today`:`<b class="hl-warn">NO VALID SETUP</b> - ${S.regime?esc(S.regime.state)+' regime: '+esc(S.regime.text||''):'no regime data'}${bl.length?`. ${bl.length} candidate(s) rejected: `+bl.slice(0,4).map(x=>esc(x.symbol)+' ('+esc(x.reason)+')').join('; '):'. Nothing passed the entry rules in the last scan.'}`;
 return `<tr><td><b>${name}</b><br><small class="mut">daily end-of-day scan</small></td><td>${isNaN(g)?'—':ageTxt(Date.now()-g)+' ago'}<br><small class="mut">${esc(S.generated_at||'')}</small></td><td>${S.scanned!=null?S.scanned:'—'} / ${S.universe!=null?(typeof S.universe==='object'?(S.universe.count||'—'):S.universe):'—'}</td><td>${b} / ${s}</td><td>${bl.length} blocked · ${(S.skipped||[]).length} skipped · ${S.rejected_dq_count||0} bad-data${(S.failed_download||[]).length?' · <span class="hl-bad">'+S.failed_download.length+' download failures</span>':''}</td><td>${why}</td></tr>`}
R.health=async function(){const el=$('#s-health');el.innerHTML=css+'<h1>Strategy Health <span class="tag PAPER">PAPER</span></h1><p class="sub">Checking the clock, the data files and the laptop runner...</p>';
 const now=new Date(),nse=GLOBALMKT.EX.find(e=>e.id==='NSE'),st=GLOBALMKT.status(nse,now),cal=API.calendar&&API.calendar.markets&&API.calendar.markets.NSE;
 const snapAge=cal&&cal.snapshot_state!=null;const L=await runner();const files=fileRows();
 const feed=L&&L.feed||{},quotes=(L&&L.quotes)||[];
 let notes=[];
 if(st.s!=='OPEN')notes.push(`NSE is <b>${st.s}</b> right now by the exchange clock (${st.l.hm} IST${st.why?', '+st.why:''}) - intraday strategies correctly wait.`);
 if(snapAge)notes.push(`The calendar file said "${esc(cal.snapshot_state)}" (a snapshot written earlier); the portal now follows the live clock instead.`);
 if(!L)notes.push('<span class="hl-bad">The laptop runner (16VITAWS LIVE) is not reachable from this browser</span> - live-price paper trading is not running here. Open this page on the laptop, or start the runner.');
 else{if(feed.state==='NEEDS LOGIN')notes.push('<span class="hl-bad">Shoonya needs login</span> - no live prices until you log in at 127.0.0.1:8765.');else if(feed.state&&feed.state!=='LIVE')notes.push(`Price feed state: <b>${esc(feed.state)}</b> (not LIVE) - the runner refuses entries on stale prices.`);}
 const lvH=(L&&L.lowvol)||{};
 const buys=((API.signals||{}).buys||[]);
 el.innerHTML=css+`<h1>Strategy Health <span class="tag PAPER">PAPER</span></h1><p class="sub">Why each strategy is or is not trading right now. Empty means a reason is shown here - never a silent blank.</p>
 <div class="card"><h3>Session & feed</h3><div class="row"><span class="pill">NSE: <b class="${st.s==='OPEN'?'hl-ok':'hl-warn'}">${st.s}</b> · ${st.l.hm} IST</span><span class="pill">Laptop runner: <b class="${L?'hl-ok':'hl-bad'}">${L?'REACHABLE':'NOT REACHABLE'}</b></span><span class="pill">Shoonya feed: <b class="${feed.state==='LIVE'?'hl-ok':'hl-bad'}">${esc(feed.state||(L?'?':'-'))}${feed.last_tick_age_s!=null?' · '+feed.last_tick_age_s+' s':''}</b></span><span class="pill">Live symbols: ${L?quotes.length:'-'}</span></div>${notes.map(n=>`<div class="hl-box">${n}</div>`).join('')||'<p class="help hl-ok">No blocking condition found: market open, feed live.</p>'}</div>
 <div class="card"><h3>Strategies</h3><div class="tbl"><table><tr><th>Strategy</th><th>Last scan</th><th>Scanned / universe</th><th>Buy / exit</th><th>Rejected</th><th>Status / reason</th></tr>
 ${sigBlock('India daily swing (auto paper)',API.signals)}${sigBlock('US daily swing (auto paper)',API.signals_us)}
 <tr><td><b>Laptop live-price paper algo</b><br><small class="mut">trades portal signals on live ticks</small></td><td>${L?'live':'—'}</td><td>${L?quotes.length+' symbols':'—'}</td><td>—</td><td>—</td><td>${!L?'<span class="hl-bad">runner not reachable</span>':st.s!=='OPEN'?'waiting for NSE open':buys.length?`watching today's ${buys.length} portal buy signal(s): ${buys.map(b=>esc(b.symbol||b.sym||'?')).join(', ')} - enters only on live, fresh prices with a valid stop and risk:reward`:'<b class="hl-warn">NO VALID SETUP</b> - today\'s portal list has no buy signals, so the laptop algo has nothing to enter'}</td></tr>
 <tr><td><b>5-minute low-volume breakout</b><br><small class="mut">runs inside the laptop runner (paper)</small></td><td>${lvH.last_scan?lvH.last_scan.at:'never'}</td><td>${lvH.universe||0}</td><td>${(lvH.stats||{}).trades||0}</td><td>${(lvH.symbols||[]).filter(r=>(r.rejected||[]).length).length}</td><td>${!L?'<span class="hl-bad">runner not reachable</span>':!L.lowvol?'<span class="hl-bad">runner is an older version - restart VISION-LIVE.bat</span>':st.s!=='OPEN'?'waiting for NSE to open (observation 09:15-09:30, entries until '+((lvH.settings||{}).LV_CUTOFF||'11:00')+')':'<span class="hl-ok">SCANNING</span> - see <a href="#intraday">Intraday 5-min</a> for each symbol\'s reason'}</td></tr>
 </table></div></div>
 <div class="card"><h3>Not connected (needs external data or setup)</h3><div class="tbl"><table><tr><th>Item</th><th>Status</th></tr>
 <tr><td>Binance spot / futures markets</td><td>public spot prices load in your browser on <a href="#intraday">Intraday 5-min</a> (no account, no orders); if Binance is blocked on your network it says DATA UNAVAILABLE</td></tr>
 <tr><td>FII / DII, bulk &amp; block deals, delivery %</td><td>${API.flows?'daily file present (see Flows); live institutional orders are not public':'<span class="hl-bad">DATA UNAVAILABLE</span>'} - NSE blocks automatic downloads from GitHub, so only what the daily file contains is shown</td></tr>
 <tr><td>Live option-chain OI / PCR</td><td>${API.options_model?'end-of-day option chain only (free data)':'<span class="hl-bad">DATA UNAVAILABLE</span>'}</td></tr>
 <tr><td>International options</td><td><span class="hl-bad">DATA UNAVAILABLE</span> - no free historical or live option feed</td></tr></table></div></div>
 <div class="card"><h3>Data files (oldest first)</h3><div class="tbl"><table><tr><th>File</th><th>Generated</th><th>Age</th></tr>${files.map(f=>`<tr><td>${esc(f.k)}</td><td>${esc(f.g)}</td><td class="${f.age>36*3600e3?'hl-warn':''}">${ageTxt(f.age)}</td></tr>`).join('')}</table></div><p class="help">Daily files are rewritten by the evening run (and some by live sessions). Amber = older than 36 h.</p></div>`};
setInterval(()=>{if(!document.hidden&&(location.hash||'').slice(1)==='health'&&!document.activeElement?.matches('input,select'))R.health()},60000);

/* ---- 3. CANDLE ANALYSIS ---- */
const CA={sym:'NIFTY',iv:'1d',cd:null,i:null,err:''};
function analyse(cd,i){const O=cd.o[i],H=cd.h[i],L=cd.l[i],C=cd.c[i],V=cd.v?cd.v[i]:null,rng=H-L,body=Math.abs(C-O),up=H-Math.max(O,C),lo=Math.min(O,C)-L,dir=C>O?'BULLISH':C<O?'BEARISH':'FLAT';
 const pv=i>0?cd.v[i-1]:null,w=Math.max(0,i-20),pri=cd.v?cd.v.slice(w,i).filter(x=>x>0):[],avg=pri.length>=5?pri.reduce((a,b)=>a+b,0)/pri.length:null;
 const rv=avg&&V!=null?V/avg:null,clv=rng>0?((C-L)-(H-C))/rng:0,pH=i>0?cd.h[i-1]:null,pL=i>0?cd.l[i-1]:null,pC=i>0?cd.c[i-1]:null;
 const hh=i>=5?Math.max(...cd.h.slice(w,i)):null,ll=i>=5?Math.min(...cd.l.slice(w,i)):null;
 const bp=rng>0?body/rng:0,tags=[];
 if(rng>0&&bp<.1)tags.push('Doji (indecision)');
 if(rng>0&&lo>=2*body&&up<=body*.5+rng*.1&&bp<.4)tags.push('Hammer-type: long lower wick, buyers rejected lower prices');
 if(rng>0&&up>=2*body&&lo<=body*.5+rng*.1&&bp<.4)tags.push('Shooting-star-type: long upper wick, sellers rejected higher prices');
 if(pH!=null&&H<pH&&L>pL)tags.push('Inside bar (range inside previous candle - compression)');
 if(pH!=null&&H>pH&&L<pL&&C!==O)tags.push((C>O?'Bullish':'Bearish')+' outside/engulfing-range candle');
 if(pC!=null&&O>pH)tags.push('Gap up (opened above previous high)');if(pC!=null&&O<pL)tags.push('Gap down (opened below previous low)');
 const brkUp=hh!=null&&C>hh,brkDn=ll!=null&&C<ll;
 let vol='Volume not available for this candle.';if(rv!=null){vol=rv>=1.5?`Volume spike: ${num(rv,1)}x the 20-candle average.`:rv>=.8?`Volume near normal (${num(rv,1)}x average).`:rv>=.5?`Volume lighter than usual (${num(rv,1)}x average).`:`LOW volume: only ${num(rv,1)}x average - candidate "reference" candle for the low-volume strategy.`}
 let conf=[];if(brkUp)conf.push(rv==null?'Closed above the 20-candle high; volume unknown so the breakout is unconfirmed.':rv>=1.5?'Breakout above the 20-candle high WITH volume expansion: confirmed.':rv<1?'Closed above the 20-candle high on below-average volume: weak, false-breakout risk.':'Closed above the 20-candle high on normal volume: moderate.');
 if(brkDn)conf.push(rv==null?'Closed below the 20-candle low; volume unknown.':rv>=1.5?'Breakdown below the 20-candle low WITH volume expansion: confirmed.':rv<1?'Closed below the 20-candle low on weak volume: false-breakdown risk.':'Closed below the 20-candle low on normal volume: moderate.');
 if(rng>0&&up/rng>.5&&rv>=1.2)conf.push('Long upper wick on high volume: rejection of higher prices.');if(rng>0&&lo/rng>.5&&rv>=1.2)conf.push('Long lower wick on high volume: rejection of lower prices.');
 const who=clv>.4?'Buyers dominated (closed near the high)':clv<-.4?'Sellers dominated (closed near the low)':'Balanced / contested (closed mid-range)';
 const next=`${dir==='BULLISH'?'Bullish':dir==='BEARISH'?'Bearish':'Neutral'} read: next candle should close ${dir==='BEARISH'?'below '+num(L)+' to confirm continuation, or above '+num(H)+' to negate it':'above '+num(H)+' to confirm continuation, or below '+num(L)+' to negate it'}${rv!=null?', ideally with volume above this candle\'s':''}.`;
 const R=H-L;return{O,H,L,C,V,rng,body,up,lo,dir,rv,clv,hh,ll,tags,vol,conf,who,next,pv,avg,pC,
  bull:{entry:H,stop:L,risk:R,t:[2,3,4].map(m=>H+R*m)},bear:{entry:L,stop:H,risk:R,t:[2,3,4].map(m=>L-R*m)}}}
function svg(cd,sel){const n=Math.min(60,cd.d.length),s=cd.d.length-n,W=900,Hh=300,pad=8,vh=60,ch=Hh-vh-pad*2;const fa=window.FIB&&CA.fib!==false?FIB.analyse(cd):null;let hi=Math.max(...cd.h.slice(s)),lo=Math.min(...cd.l.slice(s));if(fa&&fa.ok){const nb=[...fa.above.slice(0,2),...fa.below.slice(0,2)].map(x=>x.p);hi=Math.max(hi,...nb.filter(p=>p>hi&&p<hi+(hi-lo)*.6));lo=Math.min(lo,...nb.filter(p=>p<lo&&p>lo-(hi-lo)*.6))}const vm=Math.max(1,...(cd.v||[]).slice(s));const bw=(W-pad*2)/n,y=p=>pad+(hi-p)/(hi-lo||1)*ch;
 let o=`<svg class="cd-svg" viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none">`;
 for(let k=0;k<n;k++){const i=s+k,x=pad+k*bw+bw/2,up=cd.c[i]>=cd.o[i],col=up?'#2FE39A':'#FF5C7A';
  if(i===sel)o+=`<rect x="${x-bw/2}" y="0" width="${bw}" height="${Hh}" fill="rgba(56,225,255,.15)"/>`;
  o+=`<line x1="${x}" x2="${x}" y1="${y(cd.h[i])}" y2="${y(cd.l[i])}" stroke="${col}"/><rect x="${x-bw*.32}" y="${Math.min(y(cd.o[i]),y(cd.c[i]))}" width="${bw*.64}" height="${Math.max(1,Math.abs(y(cd.o[i])-y(cd.c[i])))}" fill="${col}"/>`;
  if(cd.v&&cd.v[i]>0){const vhh=cd.v[i]/vm*vh;o+=`<rect x="${x-bw*.32}" y="${Hh-pad-vhh}" width="${bw*.64}" height="${vhh}" fill="${col}" opacity=".45"/>`}
  o+=`<rect data-i="${i}" x="${x-bw/2}" y="0" width="${bw}" height="${Hh}" fill="transparent"/>`}
 if(fa&&fa.ok)o+=FIB.lines(fa,y,pad,W-pad,[lo,hi]);
 return o+'</svg>'}
async function loadCA(){CA.err='';try{CA.cd=await candles(CA.sym,CA.iv);CA.i=CA.cd.d.length-1}catch(e){CA.cd=null;CA.err=`No ${CA.iv==='1d'?'daily':CA.iv} candle file for ${CA.sym}. `+(CA.iv==='1d'?'It covers core instruments, Nifty-500 and F&O stocks the engine could download.':'Intraday candles exist only when the laptop runner has recorded them: DATA UNAVAILABLE.')}}
function detail(){const cd=CA.cd,i=CA.i,a=analyse(cd,i),k=x=>x==null?'—':num(x);
 return `<div class="card"><h3>${esc(cd.d[i])} · <span class="${a.dir==='BULLISH'?'pos':a.dir==='BEARISH'?'neg':''}">${a.dir}</span></h3>
 <div class="grid g4"><div class="kpi"><b>${k(a.O)}</b><span>Open</span></div><div class="kpi"><b>${k(a.H)}</b><span>High</span></div><div class="kpi"><b>${k(a.L)}</b><span>Low</span></div><div class="kpi"><b>${k(a.C)}</b><span>Close</span></div>
 <div class="kpi"><b>${a.V!=null?Number(a.V).toLocaleString('en-IN'):'—'}</b><span>Exact volume</span></div><div class="kpi"><b>${a.rv!=null?num(a.rv,2)+'x':'—'}</b><span>vs 20-candle avg</span></div><div class="kpi"><b>${a.pv?num((a.V/a.pv-1)*100,0)+'%':'—'}</b><span>vs previous candle</span></div><div class="kpi"><b>${num(a.body)} / ${num(a.up)} / ${num(a.lo)}</b><span>body / upper wick / lower wick</span></div></div>
 <p><b>What happened:</b> ${a.who}. ${a.vol} ${a.pC!=null?`Price ${a.C>=a.pC?'rose':'fell'} ${num(Math.abs(a.C/a.pC-1)*100)}% from the previous close.`:''} ${a.tags.length?'Pattern: '+a.tags.join('; ')+'.':''}</p>
 ${a.conf.length?`<p><b>Volume / breakout check:</b> ${a.conf.join(' ')}</p>`:''}
 <p><b>Levels:</b> previous-20 high ${k(a.hh)} (resistance / breakout) · previous-20 low ${k(a.ll)} (support / breakdown) · this candle high ${k(a.H)} / low ${k(a.L)}.</p>
 <p><b>Next candle:</b> ${a.next}</p>
 <p class="help">Buyer/seller dominance is <b>estimated from where the candle closed inside its range</b> (close-location value ${num(a.clv,2)}). True buy-vs-sell volume by price needs tick / order-flow data, which free feeds do not provide - it is not shown.</p></div>
 <div class="card"><h3>If you used this candle as the low-volume reference (paper only)</h3><div class="tbl"><table><tr><th>Direction</th><th>Entry (break of)</th><th>Stop (other end, wick included)</th><th>Risk / unit</th><th>Target 1:2</th><th>1:3</th><th>1:4</th></tr>
 <tr><td class="pos">BUY above high</td><td>${k(a.bull.entry)}</td><td>${k(a.bull.stop)}</td><td>${k(a.bull.risk)}</td>${a.bull.t.map(t=>`<td>${k(t)}</td>`).join('')}</tr>
 <tr><td class="neg">SELL below low</td><td>${k(a.bear.entry)}</td><td>${k(a.bear.stop)}</td><td>${k(a.bear.risk)}</td>${a.bear.t.map(t=>`<td>${k(t)}</td>`).join('')}</tr></table></div><p class="help">A setup is valid only if the NEXT candle breaks the level with volume expansion, before 11:00 AM on intraday charts. These are calculated levels, not a prediction.</p></div>`}
R.candle=async function(){const el=$('#s-candle');const list=(API.candles_index&&API.candles_index.symbols)||['NIFTY'];
 el.innerHTML=css+`<h1>Candle Analysis <span class="tag PAPER">PAPER</span></h1><p class="sub">Click any candle to see its exact OHLC and volume, wick and body size, volume versus previous candles, who dominated, breakout/rejection checks and what the next candle must do. Bars below the candles are each candle's own volume.</p>
 <div class="uv-row"><b>Symbol</b><input id="caSym" list="caList" value="${esc(CA.sym)}"><datalist id="caList">${list.map(s=>`<option value="${esc(s)}">`).join('')}</datalist><select id="caIv"><option value="1d">Daily</option><option value="5m">5-minute</option><option value="15m">15-minute</option><option value="1h">1-hour</option></select><button class="btn sm" id="caGo">Load</button> <button class="btn sm grey" id="caPrev">‹ prev</button><button class="btn sm grey" id="caNext">next ›</button></div><div id="caBody"></div>`;
 $('#caIv').value=CA.iv;const draw=()=>{const b=$('#caBody');if(CA.err){b.innerHTML=`<div class="danger"><b>DATA UNAVAILABLE.</b> ${esc(CA.err)} Nothing is estimated.</div>`;return}if(!CA.cd){b.innerHTML='<p class="mut">Loading...</p>';return}
  b.innerHTML=`<div class="card" style="padding:8px"><label class="mut"><input type="checkbox" id="caFib" ${CA.fib===false?'':'checked'}> Auto Fibonacci + support/resistance</label>${svg(CA.cd,CA.i)}</div>${window.FIB&&CA.fib!==false?FIB.table(FIB.analyse(CA.cd)):''}${detail()}`;$('#caFib',b).onchange=e=>{CA.fib=e.target.checked;draw()};$$('rect[data-i]',b).forEach(r=>r.onclick=()=>{CA.i=+r.dataset.i;draw()})};
 const go=async()=>{CA.sym=$('#caSym').value.trim().toUpperCase()||'NIFTY';CA.iv=$('#caIv').value;await loadCA();draw()};$('#caGo').onclick=go;
 $('#caPrev').onclick=()=>{if(CA.cd&&CA.i>0){CA.i--;draw()}};$('#caNext').onclick=()=>{if(CA.cd&&CA.i<CA.cd.d.length-1){CA.i++;draw()}};
 if(!CA.cd&&!CA.err)await loadCA();draw()};

/* ---- 4. ARCHIVED DAILY REPORTS (below today's performance) ---- */
if(!FILES.includes('daily_index'))FILES.push('daily_index');
const AR={cat:'auto_equity',per:'days',open:null,rec:null};
const CATN={auto_equity:'Automatic India equity',auto_foreign_equity:'Automatic foreign (US) equity - USD',auto_options:'Automatic options'};
const money=(v,c)=>`<span class="${v>0?'pos':v<0?'neg':''}">${c==='auto_foreign_equity'?'$':'₹'}${num(v)}</span>`;
function archiveHtml(){const D=API.daily_index;
 if(!D)return `<div class="card"><h3>Archived daily reports</h3><div class="danger"><b>DATA UNAVAILABLE.</b> The archive file appears after the next evening run (it is sealed with your pass-phrase like the other performance files - sign in if it says locked). Nothing is estimated.</div></div>`;
 const cats=D.categories&&D.categories.length?D.categories:['auto_equity'];if(!cats.includes(AR.cat))AR.cat=cats[0];
 const rows=AR.per==='days'?D.days.map(d=>({p:d.date,v:d.categories[AR.cat]})).filter(r=>r.v).reverse():(D[AR.per==='weeks'?'weekly':AR.per==='months'?'monthly':'yearly']||[]).map(d=>({p:d.period,v:d.categories[AR.cat]})).filter(r=>r.v).reverse();
 const tot=rows.reduce((a,r)=>a+r.v.net_pnl,0);
 return `<div class="card"><h3>Archived daily reports <span class="tag PAPER">PAPER</span></h3><p class="help">Every finished trading day is saved once and never edited or deleted. Each new exchange date starts at ₹0; yesterday's result stays here. Open positions are carried forward, not erased. Latest archived: <b>${esc(D.latest_archived||'none yet')}</b>.</p>
 <div class="tabs" id="arPer">${[['days','Daily'],['weeks','Weekly'],['months','Monthly'],['years','Yearly']].map(([k,t])=>`<button data-p="${k}" class="${AR.per===k?'on':''}">${t}</button>`).join('')}</div>
 <div class="uv-row"><b>Report</b><select id="arCat">${cats.map(c=>`<option value="${c}" ${c===AR.cat?'selected':''}>${esc(CATN[c]||c)}</option>`).join('')}</select><span class="pill">Total shown: ${money(tot,AR.cat)}</span></div>
 ${rows.length?`<div class="tbl"><table><tr><th>${AR.per==='days'?'Date':'Period'}</th><th class="num">Net P&amp;L (after costs)</th><th class="num">Closed trades</th>${AR.per==='days'?'<th class="num">Open carried</th><th class="num">Unrealised carried</th><th></th>':'<th class="num">Days</th><th class="num">Winning days</th>'}</tr>
 ${rows.map(r=>`<tr><td><b>${esc(r.p)}</b></td><td class="num">${money(r.v.net_pnl,AR.cat)}</td><td class="num">${r.v.closed_trades}</td>${AR.per==='days'?`<td class="num">${r.v.open_carried||0}</td><td class="num">${money(r.v.unrealized_carried||0,AR.cat)}</td><td><button class="btn sm grey" data-d="${esc(r.p)}">trades</button></td>`:`<td class="num">${r.v.days}</td><td class="num">${r.v.winning_days}</td>`}</tr>`).join('')}</table></div>`:'<p class="mut">No archived days for this report yet.</p>'}
 <div id="arDay">${AR.rec?dayHtml(AR.rec):''}</div></div>`}
function dayHtml(r){const c=(r.categories||{})[AR.cat];if(!c)return '';return `<h4>${esc(r.date)} - trades</h4>${c.trades.length?`<div class="tbl"><table><tr><th>Account</th><th>Symbol</th><th class="num">Qty</th><th class="num">Entry</th><th class="num">Exit</th><th class="num">P&amp;L</th><th>Reason</th></tr>${c.trades.map(t=>`<tr><td>${esc(t.account)}</td><td>${esc(t.symbol)}</td><td class="num">${t.qty}</td><td class="num">${num(t.entry)}</td><td class="num">${num(t.exit)}</td><td class="num">${money(t.pnl,AR.cat)}</td><td>${esc(t.reason||'')}</td></tr>`).join('')}</table></div>`:'<p class="mut">No trades closed that day.</p>'}<p class="help">Archive checksum ${esc((r.sha256||'').slice(0,16))}… · archived ${esc(r.archived_at||'')}</p>`}
function wireArchive(host){const box=document.createElement('div');box.id='arBox';box.innerHTML=archiveHtml();host.appendChild(box);
 const re=()=>{box.innerHTML=archiveHtml();wire()};const wire=()=>{const c=$('#arCat',box);if(c)c.onchange=()=>{AR.cat=c.value;AR.rec=null;re()};$$('#arPer button',box).forEach(b=>b.onclick=()=>{AR.per=b.dataset.p;AR.rec=null;re()});
  $$('[data-d]',box).forEach(b=>b.onclick=async()=>{try{const r=await siteFetch('api/daily/'+b.dataset.d+'.json?v='+Date.now(),{cache:'no-store'});if(!r.ok)throw 0;AR.rec=await vopen(await r.json(),'api/daily/'+b.dataset.d+'.json');if(!AR.rec)toast('Sign in with your pass-phrase to open this day');re()}catch(e){toast('Could not load that day')}})};wire()}
const _perf=R.perf;if(typeof _perf==='function')R.perf=async function(){const o=await _perf.apply(this,arguments);const el=$('#s-perf');if(el&&!$('#arBox',el))wireArchive(el);return o};
window.INSIGHT={analyse,fixCalendar};
})();
