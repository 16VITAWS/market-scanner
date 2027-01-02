/* SAFETY & COMPLIANCE - one screen for the controls a serious trading platform needs. Everything is free and runs in this browser or on your laptop runner.
   Tabs: Data freshness | Risk & limits | Audit log | Sessions & approvals | Compliance & risk register | Scan Builder | Import holdings | Roadmap status.
   Read-only toward the broker: nothing here can place an order. The audit log is tamper-evident (each line carries a hash of the previous one) and stays in this browser. */
(function(){
'use strict';
// ---------------------------------------------------------------- pure helpers (unit-tested through window.GOV)
const KEY='vision2:audit';
function fnv(s){let h1=0x811c9dc5,h2=0x1b873593;for(let i=0;i<s.length;i++){const c=s.charCodeAt(i);h1^=c;h1=Math.imul(h1,16777619)>>>0;h2=Math.imul(h2^c,0x85ebca6b)>>>0}return h1.toString(16).padStart(8,'0')+h2.toString(16).padStart(8,'0')}
const lineHash=(prev,e)=>fnv(prev+'|'+e.t+'|'+e.a+'|'+e.ev+'|'+e.d);
function readLog(){try{return JSON.parse(localStorage.getItem(KEY)||'[]')}catch(e){return[]}}
function writeLog(a){try{localStorage.setItem(KEY,JSON.stringify(a.slice(-1500)))}catch(e){}}
function who(){try{return (window.ACCOUNTS&&ACCOUNTS.user&&ACCOUNTS.user.email)||'this browser'}catch(e){return'this browser'}}
function log(ev,d){const a=readLog(),prev=a.length?a[a.length-1].h:'0';const e={t:new Date().toISOString(),a:who(),ev:String(ev),d:String(d==null?'':d).slice(0,160)};e.h=lineHash(prev,e);a.push(e);writeLog(a);return e}
// returns {ok, bad:index|-1, n}: every stored line must hash from the line before it (the first stored line is the anchor)
function verify(a){a=a||readLog();for(let i=1;i<a.length;i++){const e=a[i];if(lineHash(a[i-1].h,e)!==e.h)return{ok:false,bad:i,n:a.length}}return{ok:true,bad:-1,n:a.length}}
// data-freshness label from age in seconds and the kind of source
function freshLabel(kind,ageSec){if(kind==='sim')return 'SIMULATED';if(kind==='eod')return ageSec!=null&&ageSec>4*86400?'STALE':'END-OF-DAY';
  if(ageSec==null)return 'DATA UNAVAILABLE';if(kind==='live')return ageSec<=5?'LIVE':ageSec<=60?'DELAYED':'STALE';if(kind==='delayed')return ageSec>86400?'STALE':'DELAYED ~15 MIN';return 'UNKNOWN'}
// scan builder: rows = array of objects; conds = [{f,op,v}]; mode 'all'|'any'
function matchCond(r,c){const x=r[c.f];if(x==null)return false;const n=typeof x==='number';
  if(c.op==='contains')return String(x).toUpperCase().includes(String(c.v).toUpperCase());if(c.op==='=')return n?x===+c.v:String(x).toUpperCase()===String(c.v).toUpperCase();if(c.op==='!=')return n?x!==+c.v:String(x).toUpperCase()!==String(c.v).toUpperCase();
  if(!n)return false;const v=+c.v;if(isNaN(v))return false;return c.op==='>'?x>v:c.op==='>='?x>=v:c.op==='<'?x<v:c.op==='<='?x<=v:false}
function runScan(rows,conds,mode){const cs=(conds||[]).filter(c=>c&&c.f&&c.op&&c.v!==''&&c.v!=null);if(!cs.length)return rows.slice();return rows.filter(r=>mode==='any'?cs.some(c=>matchCond(r,c)):cs.every(c=>matchCond(r,c)))}
// holdings CSV: header optional; accepts symbol/instrument/stock, qty/quantity, avg/average/avg price/avg cost
function parseHoldings(text){const lines=String(text||'').replace(/\r/g,'').split('\n').map(l=>l.trim()).filter(Boolean);if(!lines.length)return{rows:[],errors:['The file is empty.']};
  const split=l=>{const o=[];let cur='',q=false;for(const ch of l){if(ch==='"')q=!q;else if((ch===','||ch==='\t'||ch===';')&&!q){o.push(cur.trim());cur=''}else cur+=ch}o.push(cur.trim());return o};
  let head=split(lines[0]).map(x=>x.toLowerCase());let hasHead=head.some(x=>/symbol|instrument|stock|name|qty|quantity|avg|average/.test(x))&&!head.some(x=>/^[0-9.]+$/.test(x));
  let iS=0,iQ=1,iA=2;if(hasHead){iS=head.findIndex(x=>/symbol|instrument|stock|name|scrip/.test(x));iQ=head.findIndex(x=>/qty|quantity|shares/.test(x));iA=head.findIndex(x=>/avg|average|cost|buy/.test(x));if(iS<0||iQ<0||iA<0)return{rows:[],errors:['Header needs symbol, quantity and average price columns.']}}
  const rows=[],errors=[],seen={};lines.slice(hasHead?1:0).forEach((l,i)=>{const c=split(l);const sym=String(c[iS]||'').toUpperCase().replace(/\.NS$|\.BO$|-EQ$/,'').replace(/[^A-Z0-9&_-]/g,'');const q=+String(c[iQ]||'').replace(/,/g,''),a=+String(c[iA]||'').replace(/[^0-9.]/g,'');
    if(!sym||!(q>0)||!(a>0)){errors.push('Line '+(i+1+(hasHead?1:0))+': needs a symbol, a quantity above 0 and a price above 0.');return}
    if(seen[sym]!==undefined){const r=rows[seen[sym]];r.avg=+((r.avg*r.qty+a*q)/(r.qty+q)).toFixed(4);r.qty+=q;return}seen[sym]=rows.length;rows.push({symbol:sym,qty:q,avg:a})});
  return{rows,errors}}
window.GOV={fnv,lineHash,verify,log,readLog,freshLabel,matchCond,runScan,parseHoldings};
window.AUDIT={log,verify,read:readLog};
if(typeof SECTIONS==='undefined')return; // unit tests load the helpers only

// ---------------------------------------------------------------- audit hooks (names only, never values or passwords)
const SENSITIVE=new Set(['live','real','livectl','brokers','settings','govern','options','chain']);
let lastScreen='';window.addEventListener('hashchange',()=>{const s=(location.hash||'').slice(1);if(s!==lastScreen&&SENSITIVE.has(s))log('open_screen',s);lastScreen=s});
try{if(window.store&&typeof store.set==='function'){const o=store.set;store.set=function(k){const r=o.apply(this,arguments);if(!/^(scan|ui_|bar_|glob_hols$)/.test(String(k))&&!/(cache|seen|tick)/i.test(String(k)))log('setting_changed',k);return r}}}catch(e){}
try{if(typeof laptopCmd==='function'){const o=laptopCmd;window.laptopCmd=laptopCmd=async function(path,body){const r=await o.apply(this,arguments);log('runner_command',String(path)+(r?' ok':' refused'));return r}}}catch(e){}

// ---------------------------------------------------------------- screen
SECTIONS.push(['govern','Safety & Compliance','🛡️']);const sm=MODULES.find(m=>m[0]==='sys');if(sm)sm[3].push('govern');
const S={tab:'fresh',scan:{conds:[{f:'rsi',op:'<',v:'30'}],mode:'all',mkt:'IN'},hold:{rows:null,errors:[]},st:null};
const TABS=[['fresh','Data freshness'],['risk','Risk & limits'],['audit','Audit log'],['sess','Sessions & approvals'],['comp','Compliance & risks'],['scan','Scan Builder'],['hold','Import holdings'],['road','Roadmap status']];
const E=s=>typeof esc==='function'?esc(s):String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const num=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const bad=(t,m)=>`<div class="danger"><b>${E(t)}: DATA UNAVAILABLE.</b> ${E(m)} Nothing is estimated.</div>`;
const csvDown=(name,rows)=>{const t=rows.map(r=>r.map(x=>{x=x==null?'':String(x);return /[",\n]/.test(x)?'"'+x.replace(/"/g,'""')+'"':x}).join(',')).join('\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:'text/csv'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)};
const chip=(l)=>{const c=l==='LIVE'?'pos':/DELAYED|END-OF-DAY|SIMULATED/.test(l)?'':'neg';return `<span class="tag ${c}" style="${c===''?'background:#3a3a1f;color:#ffe08a':''}">${E(l)}</span>`};
window.freshChip=chip;

async function runner(){try{return await (typeof laptopState==='function'?laptopState():null)}catch(e){return null}}

// ---- tabs
function tFresh(L){
  const age=(L&&L.quotes&&L.quotes.find(q=>q.sym==='NIFTY'||q.sym==='BANKNIFTY')||{}).age;
  const rows=[
   ['Live prices (laptop runner, Shoonya feed)','live',L?age:null,'Shoonya WebSocket to your laptop','Only real-time source. Paper-trading entries need a price no older than 2 s.'],
   ['Portal quotes (Yahoo Finance)','delayed',null,'yfinance, unofficial','About 15 minutes late for NSE. Research and paper only; not licensed for redistribution.'],
   ['Daily candles & scans','eod',null,'Engine run after market close','Updated once per trading day.'],
   ['Option chain in Options screen','sim',null,'Modeled from index level','A model, not the exchange chain. The laptop AI Option Chain uses broker prices when the runner is connected.'],
   ['FII / DII flows','eod',null,'NSE website, provisional','Provisional end-of-day figures; verify at the exchange.'],
   ['IPO calendar','eod',null,'Public pages (scraped)','Can be wrong or late; confirm on the exchange site before acting.'],
   ['News headlines','delayed',null,'Public RSS feeds','Headline sentiment is low-confidence.'],
   ['Mutual fund NAV','eod',null,'AMFI published NAV','Published once a day.'],
   ['Binance public prices','live',null,'data-api.binance.vision','Crypto spot; read-only.']];
  if(!L)rows[0][2]=null;
  return `<div class="card tbl"><table><tr><th>Feed</th><th>Label</th><th>Source</th><th>What to know</th></tr>${rows.map(r=>`<tr><td><b>${E(r[0])}</b></td><td>${chip(r[1]==='delayed'||r[1]==='eod'||r[1]==='sim'?freshLabel(r[1],r[2]):(L?freshLabel('live',r[2]):'DATA UNAVAILABLE'))}</td><td>${E(r[3])}</td><td>${E(r[4])}</td></tr>`).join('')}</table></div>
  <p class="help">Labels: <b>LIVE</b> = under 5 s old from your broker. <b>DELAYED</b> = known late. <b>END-OF-DAY</b> = one value per day. <b>SIMULATED</b> = modeled. <b>DATA UNAVAILABLE</b> = not connected; nothing is invented. ${L?'':'The laptop runner is not connected, so the live row shows DATA UNAVAILABLE.'}</p>`}
function tRisk(L){
  if(!L)return bad('Risk limits','The laptop runner is not connected (start VISION-LIVE.bat). Limits live on your laptop.');
  const R=L.risk||{},rb=L.real_blockers||[];
  const row=(n,v,h)=>`<tr><td><b>${E(n)}</b></td><td class="num">${v}</td><td>${E(h)}</td></tr>`;
  return `<div class="card tbl"><table><tr><th>Control</th><th class="num">Now</th><th>Meaning</th></tr>
   ${row('Mode',E(L.mode||'—')+' (asked: '+E(L.mode_requested||'—')+')','PAPER unless every real-trading lock is passed')}
   ${row('Kill switch',L.killed?'<b class="neg">ON</b>':'off','ON stops all new orders')}
   ${row('Paused',L.paused?'yes':'no','Paused keeps managing stops and targets')}
   ${row('Daily loss limit','₹'+num(R.limit,0),'Today '+num(R.today)+' · used '+(R.loss_used_pct==null?'—':R.loss_used_pct+'%')+' · '+E(R.status||''))}
   ${row('Per-trade risk','₹'+num(R.risk_per_trade,0),'Half of the daily loss limit')}
   ${row('Max order value','₹'+num(R.max_order_value,0),'Bigger orders are refused')}
   ${row('Max open positions',R.positions+' / '+R.max_positions,'Open now / allowed')}
   ${row('Orders today',R.orders_today+' / '+R.max_orders,'Used / allowed')}
   ${row('2-step unlock',E((L.twofa&&L.twofa.status)||JSON.stringify(L.twofa||'—')).slice(0,60),'Authenticator code needed to unlock real money')}</table></div>
   <div class="card"><h3>Why real orders are blocked right now</h3>${rb.length?`<ul>${rb.map(x=>`<li>${E(typeof x==='string'?x:(x.msg||x.reason||JSON.stringify(x)))}</li>`).join('')}</ul>`:'<p class="help">No blockers listed.</p>'}
   <p class="help">Change limits in your laptop settings file (MAX_DAILY_LOSS, MAX_ORDER_VALUE, MAX_OPEN_POSITIONS, MAX_ORDERS_PER_DAY). The portal shows them but cannot raise them.</p></div>`}
function tAudit(){
  const a=readLog(),v=verify(a);
  return `<div class="card"><h3>Audit log <small class="mut">kept in this browser · ${a.length} entries</small></h3>
   <p class="help">Records sign-ins, sign-outs, failed passwords, runner commands (kill switch, pause, resume), opened sensitive screens and which settings changed (names only, never values). Each line includes a fingerprint of the line before it, so an edit or deletion in the middle is detected.</p>
   <p>${v.ok?'<span class="tag pos">CHAIN INTACT</span>':'<span class="tag neg">CHAIN BROKEN at entry '+(v.bad+1)+'</span>'} <button class="btn sm" id="auV">Re-check</button> <button class="btn sm grey" id="auX">Download CSV</button></p>
   <div class="tbl"><table><tr><th>Time</th><th>Who</th><th>Event</th><th>Detail</th></tr>${a.slice(-200).reverse().map(e=>`<tr><td>${E(e.t.replace('T',' ').slice(0,19))}</td><td>${E(e.a)}</td><td>${E(e.ev)}</td><td>${E(e.d)}</td></tr>`).join('')||'<tr><td colspan="4" class="mut">Nothing recorded yet.</td></tr>'}</table></div></div>
   <p class="help">The runner on your laptop keeps its own journal of every order decision (Journal tab in the local screen). This browser log cannot be shared between devices.</p>`}
async function tSess(){
  const A=window.ACCOUNTS||{};const idle=(()=>{try{const v=localStorage.getItem('vision2:idle_min');return v==null?30:+v}catch(e){return 30}})();
  let h=`<div class="card"><h3>This device</h3><p>Idle sign-out after <input id="idl" type="number" min="0" max="600" value="${idle}" style="width:70px"> minutes (0 = never; only applies when private sign-in is on). <button class="btn sm" id="idlS">Save</button></p>
   <p class="help">Sign-in protection: 5 wrong passwords lock sign-in on this browser for 5 minutes. Passwords are stored and hashed by Google's sign-in service, never by this portal.</p></div>`;
  if(!A.on)return h+`<div class="card"><h3>Private sign-in is OFF</h3><p class="help">Without it everyone opening this page sees the same data. Paste your Firebase web config into <code>firebase-config.js</code> to turn it on (free). Set <code>requireApproval: true</code> and <code>adminEmail</code> to make every new account wait for your approval.</p></div>`;
  h+=`<div class="card"><h3>Signed in as</h3><p>${E(A.user?A.user.email:'—')} ${A.admin?'<span class="tag pos">OWNER</span>':''}</p></div>`;
  if(A.admin){let regs=[];try{regs=await A.registrations()}catch(e){}
   h+=`<div class="card tbl"><h3>Account approvals</h3>${regs.length?`<table><tr><th>Email</th><th>Registered</th><th>Status</th><th></th></tr>${regs.map(r=>`<tr><td>${E(r.email)}</td><td>${E((r.created||'').slice(0,10))}</td><td>${r.approved?'<span class="tag pos">APPROVED</span>':'<span class="tag">WAITING</span>'}</td><td>${r.approved?`<button class="btn sm grey" data-ap="${E(r.uid)}" data-y="0">Block</button>`:`<button class="btn sm" data-ap="${E(r.uid)}" data-y="1">Approve</button>`}</td></tr>`).join('')}</table>`:'<p class="help">No registrations yet (or approval is switched off in firebase-config.js).</p>'}</div>`}
  else h+=`<div class="card"><p class="help">Only the owner (adminEmail in firebase-config.js) can approve or block accounts.</p></div>`;
  return h}
function tComp(L){
  const bh=(L&&L.broker_health)||{};
  const chk=[['Real trading disabled unless every lock is passed',L?(L.mode==='REAL'?'REAL MODE ON':'OK - PAPER'):'runner not connected',L&&L.mode!=='REAL'],
   ['Registered static IP check (SEBI rule for automated orders)',L?E(JSON.stringify(bh.ip||bh.static_ip||'see Broker Desk')).slice(0,80):'runner not connected',null],
   ['Kill switch',L?(L.killed?'ON':'available, off'):'runner not connected',null],
   ['2-step unlock for real money',L?'configured on laptop':'runner not connected',null],
   ['Daily loss, order value, position and order-count limits',L&&L.risk?'set':'runner not connected',!!(L&&L.risk)],
   ['Owner approves each live order (GitHub approval + laptop 2-step)','built-in','x'],
   ['Order records kept (time, id, reason)',L?'journal + trade ledger on laptop':'runner not connected',null]];
  const RISK=[['Yahoo data may not be redistributed','Labelled DELAYED; portal is private, not published as a data service.'],['SEBI may treat automated trading as algo execution','Private use only; static IP registration and per-order owner approval before any real order.'],['Broker API limits or outages','Fresh-price check before every entry; trading pauses automatically when the feed is stale.'],['Single point of failure (your laptop)','Kill switch, paper-first, open positions keep stops; GitHub jobs continue the daily scan without the laptop.'],['Wrong or stale data causing a bad decision','Every screen shows DATA UNAVAILABLE instead of guessing; low-volume and option strategies refuse stale ticks.'],['Account sharing or leaked sign-in','Private sign-in, optional owner approval, idle sign-out, 5-try lockout, audit log.'],['Lost money in real trading','Locked until paper record passes; daily loss limit; kill switch. No tool can guarantee profit.']];
  return `<div class="card tbl"><h3>Control checklist</h3><table><tr><th>Control</th><th>Status</th></tr>${chk.map(c=>`<tr><td>${E(c[0])}</td><td>${E(c[1])}</td></tr>`).join('')}</table></div>
  <div class="card tbl"><h3>Risk register</h3><table><tr><th>Risk</th><th>How it is reduced</th></tr>${RISK.map(r=>`<tr><td>${E(r[0])}</td><td>${E(r[1])}</td></tr>`).join('')}</table></div>
  <div class="card"><h3>Disclaimer</h3><p class="help">Private, non-commercial tool for known users. It is not investment advice and the owner is not a registered adviser. Paper results do not guarantee real results. Automated orders must come from a registered static IP and a broker API client; keep records of every order. Rules change, so check your broker's and SEBI's current circulars.</p></div>`}
function scanRows(){if(typeof API==='undefined')return null;const D=S.scan.mkt==='US'?API.signals_us:API.signals;return D&&D.table?D.table:null}
function tScan(){
  const rows=scanRows();const mk=`<div class="tabs"><button class="${S.scan.mkt==='IN'?'on':''}" data-mk="IN">India</button><button class="${S.scan.mkt==='US'?'on':''}" data-mk="US">US</button></div>`;
  if(!rows||!rows.length)return mk+bad('Scan Builder','No scan table for this market yet (it appears after the next engine run).');
  const f0=rows[0],fields=Object.keys(f0).filter(k=>['number','string'].includes(typeof f0[k])&&!/^(why|contrib)$/.test(k));
  const ops=['<','<=','>','>=','=','!=','contains'];
  const saved=(typeof store!=='undefined'?store.get('scan_saved',[]):[])||[];
  const res=runScan(rows,S.scan.conds,S.scan.mode);S.res=res;
  return mk+`<div class="card"><h3>Build your own scan <small class="mut">${rows.length} stocks · ${E((S.scan.mkt==='US'?API.signals_us:API.signals).regime?.date||'')}</small></h3>
   <p class="help">Match <select id="sbM"><option value="all" ${S.scan.mode==='all'?'selected':''}>ALL</option><option value="any" ${S.scan.mode==='any'?'selected':''}>ANY</option></select> of these rules. Runs on the saved daily scan table; changes nothing and places no order.</p>
   ${S.scan.conds.map((c,i)=>`<div class="row" style="gap:6px;margin:4px 0"><select data-i="${i}" data-k="f">${fields.map(f=>`<option ${f===c.f?'selected':''}>${E(f)}</option>`).join('')}</select><select data-i="${i}" data-k="op">${ops.map(o=>`<option ${o===c.op?'selected':''}>${E(o)}</option>`).join('')}</select><input data-i="${i}" data-k="v" value="${E(c.v)}" style="width:110px"><button class="btn sm grey" data-rm="${i}">×</button></div>`).join('')}
   <p><button class="btn sm" id="sbAdd">+ Add rule</button> <button class="btn sm grey" id="sbPre">Example: oversold + volume</button> <button class="btn sm grey" id="sbSave">Save this scan</button> <button class="btn sm grey" id="sbCsv">Download CSV</button></p>
   ${saved.length?`<p class="help">Saved: ${saved.map((s,i)=>`<button class="btn sm grey" data-ld="${i}">${E(s.name)}</button><button class="btn sm grey" data-del="${i}" title="delete">×</button>`).join(' ')}</p>`:''}</div>
   <div class="card tbl"><h3>${res.length} match${res.length===1?'':'es'}</h3><table><tr><th>Symbol</th><th>Sector</th><th>Action</th><th class="num">Score</th><th class="num">Price</th><th class="num">RSI</th><th class="num">Vol×</th></tr>${res.slice(0,150).map(r=>`<tr><td><b>${E(r.symbol)}</b></td><td>${E(r.sector||'')}</td><td>${E(r.action||'')}</td><td class="num">${E(r.score)}</td><td class="num">${num(r.entry!=null?r.entry:r.price)}</td><td class="num">${E(r.rsi==null?'—':r.rsi)}</td><td class="num">${E(r.vol_ratio==null?'—':r.vol_ratio)}</td></tr>`).join('')}</table>${res.length>150?'<p class="help">Showing the first 150; download the CSV for all.</p>':''}</div>`}
function tHold(){
  const h=S.hold;return `<div class="card"><h3>Import real holdings from a CSV file</h3>
   <p class="help">Export your holdings from your broker app (or type them in Excel) with columns <b>symbol, quantity, average price</b>. They go into Portfolio &gt; Real holdings, separate from paper accounts. A symbol already there is replaced. Nothing is sent anywhere.</p>
   <p><input type="file" id="hfile" accept=".csv,.txt"> <textarea id="htxt" rows="4" style="width:100%" placeholder="or paste lines like: RELIANCE,10,2450.5"></textarea></p><p><button class="btn sm" id="hPrev">Preview</button></p>
   ${h.rows?`<div class="tbl"><table><tr><th>Symbol</th><th class="num">Qty</th><th class="num">Avg</th></tr>${h.rows.map(r=>`<tr><td>${E(r.symbol)}</td><td class="num">${r.qty}</td><td class="num">${num(r.avg)}</td></tr>`).join('')}</table></div>${h.errors.length?`<div class="danger">${h.errors.map(E).join('<br>')}</div>`:''}${h.rows.length?`<p><button class="btn" id="hGo">Import ${h.rows.length} holding${h.rows.length>1?'s':''}</button></p>`:''}`:''}</div>`}
const ROAD=[
 ['Phase 1 · Core (paper)','Private sign-in with owner approval','BUILT (off until you add Firebase keys)'],['','Dashboard, watchlist, market snapshot','BUILT'],['','Charts with indicators, drawings, replay','BUILT (Chart Lab, Charts)'],['','Pre-built scanners','BUILT'],['','Paper portfolio and manual entry','BUILT'],['','Alerts','BUILT (phone push); email not built'],['','IPO calendar','PARTLY (scraped; verify at the exchange)'],['','Per-order and daily risk controls','BUILT'],['','Paper-trading engine','BUILT'],['','Automated tests','BUILT (pytest + browser checks); coverage % not measured'],
 ['Phase 2 · Data & UX','Broker dry-run with live feed','BUILT (Shoonya live prices, paper orders)'],['','Backtesting screen','BUILT (Research); your own rule editor: Scan Builder here, full strategy editor NOT built'],['','Holdings import','BUILT (CSV, here); broker sync NOT built'],['','IPO allotment tracking','NOT built'],['','News filter and mutual-fund overview','BUILT'],['','Drag-and-drop layout','NOT built (bars can be folded)'],['','Error monitoring','PARTLY (health screens, audit log); Sentry-style service NOT built'],
 ['Phase 3 · Live (controlled)','Owner approval for each live order','BUILT (locked)'],['','Kill switch','BUILT'],['','Static IP check','BUILT'],['','Order and action logging','BUILT (laptop journal + browser audit log)'],
 ['Phase 4 · Later','Auto-trading gate on proven record','BUILT (locked)'],['','Options payoff / Greeks / chain scoring','BUILT'],['','Market-regime (HMM) forecast','BUILT'],
 ['Not applied on purpose','React + FastAPI + Postgres server rebuild','Skipped: needs a paid server; your portal stays free on GitHub Pages'],['','Paid data (Kite Connect) and TradingView library','Skipped: free only, as you asked'],['','Removing old page files','Skipped: you asked to keep features; merge comes from your marked list'],['','Server-side JWT, CAPTCHA, SQL encryption','Not possible without a server; Firebase sign-in covers passwords and rate limits']];
function tRoad(){return `<div class="card tbl"><table><tr><th>Stage</th><th>Item</th><th>Status</th></tr>${ROAD.map(r=>`<tr><td><b>${E(r[0])}</b></td><td>${E(r[1])}</td><td>${E(r[2])}</td></tr>`).join('')}</table></div>`}

// ---- render + wiring
R.govern=async function(){const el=$('#s-govern');const L=['fresh','risk','comp'].includes(S.tab)?await runner():null;
  const body=S.tab==='fresh'?tFresh(L):S.tab==='risk'?tRisk(L):S.tab==='audit'?tAudit():S.tab==='sess'?await tSess():S.tab==='comp'?tComp(L):S.tab==='scan'?tScan():S.tab==='hold'?tHold():tRoad();
  el.innerHTML=`<h1>Safety &amp; Compliance <small class="mut">controls, data labels, audit, scans, imports</small></h1><div class="tabs" id="gvT" style="flex-wrap:wrap">${TABS.map(t=>`<button class="${S.tab===t[0]?'on':''}" data-t="${t[0]}">${t[1]}</button>`).join('')}</div><div id="gvB">${body}</div>`;
  el.querySelectorAll('#gvT [data-t]').forEach(b=>b.onclick=()=>{S.tab=b.dataset.t;R.govern()});
  wire(el)};
function wire(el){const $q=s=>el.querySelector(s),all=s=>el.querySelectorAll(s);
  if(S.tab==='audit'){$q('#auV')&&($q('#auV').onclick=()=>R.govern());$q('#auX')&&($q('#auX').onclick=()=>csvDown('audit-log.csv',[['time','who','event','detail','hash'],...readLog().map(e=>[e.t,e.a,e.ev,e.d,e.h])]))}
  if(S.tab==='sess'){$q('#idlS')&&($q('#idlS').onclick=()=>{try{localStorage.setItem('vision2:idle_min',String(Math.max(0,Math.min(600,+$q('#idl').value||0))))}catch(e){}log('setting_changed','idle_min');if(typeof toast==='function')toast('Saved')});
    all('[data-ap]').forEach(b=>b.onclick=async()=>{try{await ACCOUNTS.approve(b.dataset.ap,b.dataset.y==='1');R.govern()}catch(e){if(typeof toast==='function')toast('Could not change: '+(e.message||e))}})}
  if(S.tab==='scan'){all('[data-mk]').forEach(b=>b.onclick=()=>{S.scan.mkt=b.dataset.mk;R.govern()});
    $q('#sbM')&&($q('#sbM').onchange=e=>{S.scan.mode=e.target.value;R.govern()});
    all('[data-k]').forEach(x=>x.onchange=()=>{S.scan.conds[+x.dataset.i][x.dataset.k]=x.value;R.govern()});
    all('[data-rm]').forEach(b=>b.onclick=()=>{S.scan.conds.splice(+b.dataset.rm,1);R.govern()});
    $q('#sbAdd')&&($q('#sbAdd').onclick=()=>{S.scan.conds.push({f:'score',op:'>',v:''});R.govern()});
    $q('#sbPre')&&($q('#sbPre').onclick=()=>{S.scan.conds=[{f:'rsi',op:'<',v:'35'},{f:'vol_ratio',op:'>',v:'1.5'}];S.scan.mode='all';R.govern()});
    $q('#sbSave')&&($q('#sbSave').onclick=()=>{const n=prompt('Name for this scan');if(!n)return;const a=(store.get('scan_saved',[])||[]).filter(s=>s.name!==n);a.push({name:n,conds:S.scan.conds,mode:S.scan.mode});store.set('scan_saved',a);R.govern()});
    all('[data-ld]').forEach(b=>b.onclick=()=>{const s=(store.get('scan_saved',[])||[])[+b.dataset.ld];if(s){S.scan.conds=JSON.parse(JSON.stringify(s.conds));S.scan.mode=s.mode;R.govern()}});
    all('[data-del]').forEach(b=>b.onclick=()=>{const a=store.get('scan_saved',[])||[];a.splice(+b.dataset.del,1);store.set('scan_saved',a);R.govern()});
    $q('#sbCsv')&&($q('#sbCsv').onclick=()=>{const r=S.res||[];if(!r.length)return;const ks=Object.keys(r[0]).filter(k=>typeof r[0][k]!=='object');csvDown('scan.csv',[ks,...r.map(x=>ks.map(k=>x[k]))])})}
  if(S.tab==='hold'){const prev=()=>{const t=$q('#htxt').value;S.hold=parseHoldings(t);R.govern()};
    $q('#hfile')&&($q('#hfile').onchange=e=>{const f=e.target.files[0];if(!f)return;const rd=new FileReader();rd.onload=()=>{S.hold=parseHoldings(String(rd.result));R.govern()};rd.readAsText(f)});
    $q('#hPrev')&&($q('#hPrev').onclick=prev);
    $q('#hGo')&&($q('#hGo').onclick=()=>{try{const b=book();b.holdings=b.holdings||[];S.hold.rows.forEach(r=>{const i=b.holdings.findIndex(h=>(h.sym||h.symbol)===r.symbol);const rec=Object.assign({broker:'import',added:new Date().toISOString().slice(0,10)},i>=0?b.holdings[i]:{},{sym:r.symbol,qty:r.qty,avg:r.avg});delete rec.symbol;if(i>=0)b.holdings[i]=rec;else b.holdings.push(rec)});saveBook(b);log('holdings_imported',S.hold.rows.length+' rows');if(typeof toast==='function')toast('Imported '+S.hold.rows.length);S.hold={rows:null,errors:[]};R.govern()}catch(e){if(typeof toast==='function')toast('Import failed: '+e.message)}})}
}
})();
