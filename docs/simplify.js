/* SIMPLE MENU + ONE-PAGE SCREENER.
   1) Re-groups the left menu into 10 plain groups (Home, Charts, Screener, Trade, Options, Portfolio, Research, Invest, Alerts, System) the way
      TradingView / Groww do it. Duplicate screens are removed from the menu and old links still work: they open the screen that replaced them.
   2) Adds "Screener": every stock the portal knows (daily scan + sectors + F&O list) in ONE table with filters, sorting, saved filters, CSV, chart button.
   Nothing here places an order. The old screens' code is untouched; only the menu changed. */
(function(){
'use strict';
// ---------------------------------------------------------------- pure helpers (unit-tested through window.SIMP)
const SCREEN_FIELDS=[['price','Price'],['chg','% change'],['rsi','RSI'],['vol_ratio','Volume ×'],['score','Score'],['ai_p','AI probability'],['turnover_cr','Turnover ₹ Cr']];
// merge the three stock sources by symbol; every value stays null when a source does not have it
function mergeStocks(sig,sec,fno){const m=new Map();const row=s=>{if(!m.has(s))m.set(s,{symbol:s,sector:null,price:null,chg:null,action:null,score:null,ai_p:null,rsi:null,vol_ratio:null,turnover_cr:null,atr:null,fno:false,lot:null,setup:null,why:null});return m.get(s)};
  (sig||[]).forEach(r=>{const o=row(r.symbol);o.sector=r.sector||o.sector;o.price=r.entry!=null?r.entry:r.price!=null?r.price:o.price;o.action=r.action||null;o.score=r.score!=null?r.score:null;o.ai_p=r.ai_p!=null?Math.round(r.ai_p*100):null;o.rsi=r.rsi!=null?r.rsi:null;o.vol_ratio=r.vol_ratio!=null?r.vol_ratio:null;o.turnover_cr=r.turnover_cr!=null?r.turnover_cr:null;o.atr=r.atr!=null?r.atr:null});
  (sec||[]).forEach(s=>(s.stocks||[]).forEach(x=>{const o=row(x.symbol);o.sector=o.sector||s.name;if(o.price==null&&x.close!=null)o.price=x.close;if(x.chg!=null)o.chg=x.chg}));
  (fno||[]).forEach(f=>{const o=row(f.symbol);o.fno=true;o.lot=f.lot_size!=null?f.lot_size:null;o.sector=o.sector||f.sector||null;if(o.price==null&&f.price!=null)o.price=f.price;if(f.change_pct!=null)o.chg=f.change_pct;if(o.vol_ratio==null&&f.relative_volume!=null)o.vol_ratio=f.relative_volume;o.setup=f.setup||null});
  return[...m.values()]}
// f = {q, sector, action, fnoOnly, min:{field:v}, max:{field:v}}; a row with no value for a filtered field is left out (never guessed)
function applyFilters(rows,f){const q=(f.q||'').toUpperCase();return rows.filter(r=>{if(q&&!(r.symbol.includes(q)||(r.sector||'').toUpperCase().includes(q)))return false;if(f.sector&&r.sector!==f.sector)return false;if(f.action&&r.action!==f.action)return false;if(f.fnoOnly&&!r.fno)return false;
  for(const k in (f.min||{})){const v=f.min[k];if(v===''||v==null||isNaN(+v))continue;if(r[k]==null||r[k]<+v)return false}
  for(const k in (f.max||{})){const v=f.max[k];if(v===''||v==null||isNaN(+v))continue;if(r[k]==null||r[k]>+v)return false}return true})}
function sortRows(rows,key,dir){const d=dir==='asc'?1:-1;return rows.slice().sort((a,b)=>{const x=a[key],y=b[key];if(x==null&&y==null)return 0;if(x==null)return 1;if(y==null)return -1;return typeof x==='string'?d*x.localeCompare(y):d*(x-y)})}
window.SIMP={mergeStocks,applyFilters,sortRows,SCREEN_FIELDS};
if(typeof SECTIONS==='undefined')return;

// ---------------------------------------------------------------- menu
SECTIONS.push(['screener','Screener','🔎']);
const GROUPS=[
 ['today','Home','🏠',['home','markets','news','flows']],
 ['charts','Charts','📈',['charts','desk','candle','chartlab','terminal']],
 ['screen','Screener','🔎',['screener','scanners','sectors','fnomaster']],
 ['trade','Trade','⚡',['fnodesk','intraday','fibswing','paper','manual','algo','cmd','live','livectl']],
 ['opt','Options','⛓',['options','chain']],
 ['pf','Portfolio','📊',['portfolio','perf']],
 ['rsch','Research','🔬',['research','lab','health','brain','intel','owners','global','value']],
 ['invest','Invest','💰',['funds','ipos','plan']],
 ['alrt','Alerts','🔔',['alerts']],
 ['sys','System','⚙️',['govern','data','engine','brokers','settings']]];
// old screen -> the screen that replaced it (old links, bookmarks and "open chart" buttons keep working)
const ALIAS={overview:'home',scanner:'screener',real:'livectl',diag:'data'};
const NAMES={desk:'My Desk (movable windows)',intraday:'Intraday 5-min (default)',fibswing:'Fibonacci swing (paper)',fnodesk:'F&O desk (choose stocks)',charts:'Charts',chartlab:'Replay & Practice',candle:'Candle Analysis',terminal:'TradingView widgets',screener:'Screener',scanners:'Ready-made scans',sectors:'Sectors',fnomaster:'F&O stocks',paper:'Paper trading',manual:'My manual trades',algo:'Auto trader',intraday:'Intraday 5-min',cmd:'Command center',live:'Live desk',livectl:'Live trading (locked)',lab:'Strategy Lab',health:'Strategy health',brain:'Trading brain',global:'Global strategy',markets:'World markets',flows:'Big-money flows',perf:'Daily performance',data:'Data & health',engine:'Engine',govern:'Safety & Compliance'};
const have=new Set(SECTIONS.map(s=>s[0]));
SECTIONS.forEach(s=>{if(NAMES[s[0]])s[1]=NAMES[s[0]]});
const placed=new Set();MODULES.length=0;
GROUPS.forEach(g=>{const ids=g[3].filter(id=>have.has(id));ids.forEach(i=>placed.add(i));MODULES.push([g[0],g[1],g[2],ids])});
const sys=MODULES.find(m=>m[0]==='sys');SECTIONS.forEach(s=>{if(!placed.has(s[0])&&!ALIAS[s[0]]){sys[3].push(s[0]);placed.add(s[0])}});   // nothing is ever orphaned
try{const _show=show;window.show=show=function(id){return _show(ALIAS[id]||id)}}catch(e){}
window.MENU={groups:()=>MODULES.map(m=>[m[1],m[3].slice()]),alias:ALIAS};

// ---------------------------------------------------------------- screener screen
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const f2=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const SC={mkt:'IN',f:{q:'',sector:'',action:'',fnoOnly:false,min:{},max:{}},key:'turnover_cr',dir:'desc',lim:150};
const PRE=[['All stocks',{}],['Top gainers',{min:{chg:0.5},key:'chg',dir:'desc'}],['Top losers',{max:{chg:-0.5},key:'chg',dir:'asc'}],['Oversold (RSI under 30)',{max:{rsi:30},key:'rsi',dir:'asc'}],['Overbought (RSI over 70)',{min:{rsi:70},key:'rsi',dir:'desc'}],['Volume surge (2×+)',{min:{vol_ratio:2},key:'vol_ratio',dir:'desc'}],['Buy signals',{action:'BUY',key:'score',dir:'desc'}],['Sell signals',{action:'SELL',key:'score',dir:'asc'}],['F&O stocks',{fnoOnly:true}]];
const saved=()=>{try{const v=store.get('screener_saved',[]);return Array.isArray(v)?v:JSON.parse(v)}catch(e){return[]}};
function data(){if(typeof API==='undefined')return null;const sg=SC.mkt==='US'?API.signals_us:API.signals;const sig=sg&&sg.table||[];
  if(SC.mkt==='US')return{rows:mergeStocks(sig,[],[]),asof:sg&&sg.regime&&sg.regime.date,note:'US large caps (daily scan).'};
  const sec=API.sectors&&API.sectors.available!==false?API.sectors.sectors||[]:[],fno=API.fno_master&&API.fno_master.available!==false?API.fno_master.stocks||[]:[];
  if(!sig.length&&!sec.length&&!fno.length)return null;
  return{rows:mergeStocks(sig,sec,fno),asof:(sg&&sg.regime&&sg.regime.date)||(API.sectors&&API.sectors.as_of),note:`${sig.length} scored stocks + ${sec.length} sectors + ${fno.length} F&O stocks, merged by symbol. Blank = that source has no value (nothing is estimated).`}}
R.screener=function(){const el=$('#s-screener'),D=data();
  const head=`<h1>Screener <small class="mut">all stocks · one page · filters</small></h1><div class="tabs"><button class="${SC.mkt==='IN'?'on':''}" data-mk="IN">🇮🇳 India</button><button class="${SC.mkt==='US'?'on':''}" data-mk="US">🇺🇸 US</button></div>`;
  if(!D)return el.innerHTML=head+`<div class="danger"><b>DATA UNAVAILABLE.</b> No scan, sector or F&O file has been produced yet (they appear after the evening run). Nothing is estimated.</div>`,wireMk(el);
  const sectors=[...new Set(D.rows.map(r=>r.sector).filter(Boolean))].sort(),F=SC.f,sv=saved();
  const rng=(k,l)=>`<label>${l} <input data-min="${k}" type="number" step="any" value="${E(F.min[k]??'')}" placeholder="min" style="width:68px"> – <input data-max="${k}" type="number" step="any" value="${E(F.max[k]??'')}" placeholder="max" style="width:68px"></label>`;
  el.innerHTML=head+`<div class="card"><div class="row">${PRE.map(([n],i)=>`<button class="btn sm grey" data-pre="${i}">${E(n)}</button>`).join('')}</div>
   <div class="uv-row" style="margin-top:8px"><label>Search <input id="scQ" value="${E(F.q)}" placeholder="symbol or sector" style="width:150px"></label>
    <label>Sector <select id="scSec"><option value="">All</option>${sectors.map(s=>`<option ${s===F.sector?'selected':''}>${E(s)}</option>`).join('')}</select></label>
    <label>Signal <select id="scAct"><option value="">All</option>${['BUY','SELL','NONE'].map(s=>`<option ${s===F.action?'selected':''}>${s}</option>`).join('')}</select></label>
    ${SC.mkt==='IN'?`<label><input type="checkbox" id="scFno" ${F.fnoOnly?'checked':''}> F&amp;O only</label>`:''}</div>
   <div class="uv-row">${SCREEN_FIELDS.map(([k,l])=>rng(k,l)).join('')}</div>
   <div class="row"><button class="btn sm" id="scApply">Apply</button><button class="btn sm grey" id="scReset">Reset</button><button class="btn sm grey" id="scSave">Save these filters</button><button class="btn sm grey" id="scCsv">Download CSV</button>${sv.length?sv.map((s,i)=>`<button class="btn sm grey" data-ld="${i}">${E(s.name)}</button><a href="#" data-dl="${i}" title="delete">✕</a>`).join(' '):''}</div></div>
   <div id="scOut"></div><p class="help">${E(D.note)} As of ${E(D.asof||'—')}. Prices are end-of-day. For live prices open a chart or the Auto trader.</p>`;
  const draw=()=>{const rows=sortRows(applyFilters(D.rows,SC.f),SC.key,SC.dir),show=rows.slice(0,SC.lim);SC.last=rows;
    const C=[['symbol','Symbol','l'],['sector','Sector','l'],['price','Price'],['chg','% chg'],['action','Signal','l'],['score','Score'],['ai_p','AI %'],['rsi','RSI'],['vol_ratio','Vol ×'],['turnover_cr','₹ Cr'],['lot','Lot']];
    $('#scOut',el).innerHTML=`<div class="card tbl"><h3>${rows.length} stock${rows.length===1?'':'s'}</h3><table><tr>${C.map(([k,l,a])=>`<th class="${a==='l'?'':'num'}" data-sort="${k}" style="cursor:pointer">${l}${SC.key===k?(SC.dir==='asc'?' ▲':' ▼'):''}</th>`).join('')}<th></th></tr>${show.map(r=>`<tr><td><b>${E(r.symbol)}</b>${r.fno?' <small class="mut">F&amp;O</small>':''}</td><td>${E(r.sector||'')}</td><td class="num">${f2(r.price)}</td><td class="num ${r.chg>0?'pos':r.chg<0?'neg':''}">${r.chg==null?'—':(r.chg>0?'+':'')+f2(r.chg)}</td><td>${r.action?tag(r.action):'—'}</td><td class="num">${r.score==null?'—':r.score}</td><td class="num">${r.ai_p==null?'—':r.ai_p+'%'}</td><td class="num">${r.rsi==null?'—':r.rsi}</td><td class="num">${r.vol_ratio==null?'—':r.vol_ratio}</td><td class="num">${f2(r.turnover_cr,0)}</td><td class="num">${r.lot==null?'—':r.lot}</td><td><button class="btn sm grey" data-ch="${E(r.symbol)}">chart</button></td></tr>`).join('')||'<tr><td colspan="12" class="mut">No stock matches these filters.</td></tr>'}</table>${rows.length>SC.lim?`<p><button class="btn sm grey" id="scMore">Show 150 more</button> <span class="help">showing ${SC.lim} of ${rows.length}</span></p>`:''}</div>`;
    $$('[data-sort]',el).forEach(h=>h.onclick=()=>{const k=h.dataset.sort;SC.dir=SC.key===k&&SC.dir==='desc'?'asc':'desc';SC.key=k;draw()});
    $$('[data-ch]',el).forEach(b=>b.onclick=()=>openChart(b.dataset.ch));const mo=$('#scMore',el);if(mo)mo.onclick=()=>{SC.lim+=150;draw()}};
  const read=()=>{SC.f.q=$('#scQ',el).value.trim();SC.f.sector=$('#scSec',el).value;SC.f.action=$('#scAct',el).value;const fo=$('#scFno',el);SC.f.fnoOnly=!!(fo&&fo.checked);SC.f.min={};SC.f.max={};$$('[data-min]',el).forEach(i=>{if(i.value!=='')SC.f.min[i.dataset.min]=i.value});$$('[data-max]',el).forEach(i=>{if(i.value!=='')SC.f.max[i.dataset.max]=i.value})};
  ['#scQ','#scSec','#scAct','#scFno'].forEach(id=>{const x=$(id,el);if(x)x.oninput=()=>{read();SC.lim=150;draw()}});$$('[data-min],[data-max]',el).forEach(i=>i.onchange=()=>{read();draw()});
  $('#scApply',el).onclick=()=>{read();draw()};
  $('#scReset',el).onclick=()=>{SC.f={q:'',sector:'',action:'',fnoOnly:false,min:{},max:{}};SC.key='turnover_cr';SC.dir='desc';SC.lim=150;R.screener()};
  $$('[data-pre]',el).forEach(b=>b.onclick=()=>{const p=PRE[+b.dataset.pre][1];SC.f={q:'',sector:'',action:p.action||'',fnoOnly:!!p.fnoOnly,min:{...(p.min||{})},max:{...(p.max||{})}};if(p.key){SC.key=p.key;SC.dir=p.dir}else{SC.key='turnover_cr';SC.dir='desc'}SC.lim=150;R.screener()});
  $('#scSave',el).onclick=()=>{const n=prompt('Name for these filters');if(!n)return;read();const a=saved().filter(s=>s.name!==n);a.push({name:n,f:JSON.parse(JSON.stringify(SC.f)),key:SC.key,dir:SC.dir});store.set('screener_saved',JSON.stringify(a));R.screener()};
  $$('[data-ld]',el).forEach(b=>b.onclick=()=>{const s=saved()[+b.dataset.ld];if(s){SC.f=JSON.parse(JSON.stringify(s.f));SC.key=s.key;SC.dir=s.dir;R.screener()}});
  $$('[data-dl]',el).forEach(a=>a.onclick=ev=>{ev.preventDefault();const v=saved();v.splice(+a.dataset.dl,1);store.set('screener_saved',JSON.stringify(v));R.screener()});
  $('#scCsv',el).onclick=()=>{const r=SC.last||[];const ks=['symbol','sector','price','chg','action','score','ai_p','rsi','vol_ratio','turnover_cr','fno','lot'];const t=[ks,...r.map(x=>ks.map(k=>x[k]))].map(l=>l.map(v=>{v=v==null?'':String(v);return /[",\n]/.test(v)?'"'+v.replace(/"/g,'""')+'"':v}).join(',')).join('\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:'text/csv'}));a.download='screener.csv';a.click()};
  wireMk(el);draw()};
function wireMk(el){$$('[data-mk]',el).forEach(b=>b.onclick=()=>{SC.mkt=b.dataset.mk;R.screener()})}
})();

// ---- the 5-minute low-volume breakout is the DEFAULT intraday strategy: say so on Home, with its live paper status
(function(){
 if(typeof SECTIONS==='undefined'||typeof R==='undefined')return;const prev=R.home;if(typeof prev!=='function')return;
 R.home=async function(){
  const r=await prev.apply(this,arguments);
  try{
   const el=$('#s-home');if(!el)return r;
   const L=(typeof hubFresh==='function'&&hubFresh())||await laptopState();
   const lv=L&&L.lowvol,st=(lv&&lv.stats)||{};
   const body=!L?'Laptop runner not reachable - DATA UNAVAILABLE. Start VISION-LIVE.bat; the strategy trades paper money by itself once NSE is open.'
    :!lv?'Runner is an older version - restart VISION-LIVE.bat.'
    :`Paper auto-trading is ON. ${(lv.last_scan||{}).note||''} Trades today <b>${st.trades==null?'—':st.trades}</b> · net <b>${st.net==null?'—':st.net}</b> · open <b>${(lv.positions||[]).length}</b>. Rules: observe 09:15-09:30, lowest-volume candle is the reference, a closed candle beyond it with volume expansion in the market's direction = entry, stop at the other end, targets 1:2.`;
   el.querySelectorAll('.lvBanner').forEach(x=>x.remove());
   const d=document.createElement('div');d.className='card lvBanner';
   d.innerHTML=`<h3>⏱️ Default intraday strategy: 5-minute low-volume breakout <span class="tag PAPER">PAPER</span></h3><p>${body}</p><p><a class="btn sm" href="#intraday" onclick="show('intraday');return false">Open Intraday 5-min</a></p>`;
   el.insertBefore(d,el.children[1]||null);
  }catch(e){}
  return r};
})();
