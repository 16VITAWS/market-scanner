/* GLOBAL MARKETS - exchange clocks/time zones, universal market-direction engine, strategy settings, live-permission matrix, implementation report.
   PAPER ONLY. Places no orders, has no link to any broker. Nothing here is a price or a statistic: numbers appear only if you type them. */
(function(){
'use strict';
SECTIONS.push(['global','Global Markets','🌍']);
const um=MODULES.find(m=>m[0]==='univ');
if(um)um[3].push('global');else MODULES.splice(2,0,['univ','Sectors & F&O','🧭',['global']]);
// sessions in the exchange's LOCAL time; [h,m]. Holidays/half-days are NOT hardcoded (see calendar note).
const EX=[
 {id:'NSE',n:'NSE / BSE',c:'India',tz:'Asia/Kolkata',cur:'INR',pre:[9,0],o:[9,15],c2:[15,30],post:null,idx:'NIFTY 50, BANK NIFTY'},
 {id:'US',n:'NYSE / NASDAQ',c:'United States',tz:'America/New_York',cur:'USD',pre:[4,0],o:[9,30],c2:[16,0],post:[20,0],idx:'S&P 500, NASDAQ Composite, Dow, Russell 2000'},
 {id:'LSE',n:'LSE',c:'United Kingdom',tz:'Europe/London',cur:'GBP',pre:[5,0],o:[8,0],c2:[16,30],post:null,idx:'FTSE 100'},
 {id:'EUX',n:'Euronext (Paris)',c:'Europe',tz:'Europe/Paris',cur:'EUR',pre:[7,15],o:[9,0],c2:[17,30],post:null,idx:'CAC 40, STOXX 50'},
 {id:'XET',n:'XETRA',c:'Germany',tz:'Europe/Berlin',cur:'EUR',pre:[8,0],o:[9,0],c2:[17,30],post:null,idx:'DAX'},
 {id:'TSE',n:'TSE (Tokyo)',c:'Japan',tz:'Asia/Tokyo',cur:'JPY',pre:null,o:[9,0],c2:[15,30],lunch:[[11,30],[12,30]],post:null,idx:'Nikkei 225'},
 {id:'HKEX',n:'HKEX',c:'Hong Kong',tz:'Asia/Hong_Kong',cur:'HKD',pre:[9,0],o:[9,30],c2:[16,0],lunch:[[12,0],[13,0]],post:null,idx:'Hang Seng'},
 {id:'SGX',n:'SGX',c:'Singapore',tz:'Asia/Singapore',cur:'SGD',pre:[8,30],o:[9,0],c2:[17,0],post:null,idx:'STI'},
 {id:'ASX',n:'ASX',c:'Australia',tz:'Australia/Sydney',cur:'AUD',pre:[7,0],o:[10,0],c2:[16,0],post:null,idx:'ASX 200'}];
const g=(k,d)=>store.get(k,d),p=(k,v)=>store.set(k,v);
const M=(a)=>a?a[0]*60+a[1]:null;
function parts(tz,t){const f=new Intl.DateTimeFormat('en-GB',{timeZone:tz,hour12:false,weekday:'short',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});const o={};f.formatToParts(t).forEach(x=>o[x.type]=x.value);return{wd:o.weekday,date:`${o.year}-${o.month}-${o.day}`,min:(+o.hour%24)*60+ +o.minute,sec:+o.second,hm:`${o.hour}:${o.minute}`}}
function hols(){return new Set(String(g('glob_hols','')).split(/[\s,;]+/).filter(Boolean))} // typed as EXCHANGE:YYYY-MM-DD
function status(e,t){const l=parts(e.tz,t),wk=l.wd==='Sat'||l.wd==='Sun',hol=hols().has(e.id+':'+l.date);
 if(wk)return{s:'CLOSED',why:'weekend',l};if(hol)return{s:'CLOSED',why:'holiday you entered',l};
 const m=l.min,o=M(e.o),c=M(e.c2),pre=M(e.pre),post=M(e.post);
 if(e.lunch&&m>=M(e.lunch[0])&&m<M(e.lunch[1]))return{s:'LUNCH BREAK',why:'',l};
 if(m>=o&&m<c)return{s:'OPEN',why:m<o+15?'first 15 min: observe only, no trading':'',l};
 if(pre!=null&&m>=pre&&m<o)return{s:'PRE-MARKET',why:'',l};
 if(post!=null&&m>=c&&m<post)return{s:'POST-MARKET',why:'',l};
 return{s:'CLOSED',why:'',l}}
function offsetMin(tz,t){const l=parts(tz,t);const u=new Date(t);const asUTC=Date.UTC(+l.date.slice(0,4),+l.date.slice(5,7)-1,+l.date.slice(8,10),Math.floor(l.min/60),l.min%60,l.sec);return Math.round((asUTC-t.getTime())/60000)}
function nextOpen(e,t){const H=hols();for(let d=0;d<10;d++){const base=new Date(t.getTime()+d*864e5);const l=parts(e.tz,base);if(l.wd==='Sat'||l.wd==='Sun'||H.has(e.id+':'+l.date))continue;
  const off=offsetMin(e.tz,base);const y=+l.date.slice(0,4),mo=+l.date.slice(5,7)-1,da=+l.date.slice(8,10);const utc=Date.UTC(y,mo,da,e.o[0],e.o[1])-off*60000;if(utc>t.getTime())return new Date(utc)}return null}
const dur=ms=>{const m=Math.floor(ms/60000),h=Math.floor(m/60);return h>=24?Math.floor(h/24)+'d '+(h%24)+'h':h+'h '+String(m%60).padStart(2,'0')+'m'};
const G={tab:'over'};
const css='<style>.gm-pill{padding:2px 8px;border-radius:10px;font-size:12px;font-weight:600}.gm-OPEN{background:#12351f;color:#2FE39A}.gm-CLOSED{background:#2a2a33;color:#9aa}.gm-PRE-MARKET,.gm-POST-MARKET,.gm-LUNCH{background:#3a3010;color:#FFC857}</style>';
function tabs(){return `<div class="tabs" id="gmTabs">${[['over','Market clocks'],['dir','Market direction'],['set','Strategy settings'],['perm','Live permissions'],['rep','Implementation report']].map(([k,t])=>`<button data-t="${k}" class="${G.tab===k?'on':''}">${t}</button>`).join('')}</div>`}
function tOver(){const now=new Date();return `<p class="help">Times come from your device clock converted to each exchange's own time zone (daylight-saving handled by the time-zone database). <b>Holiday / half-day calendar: not loaded.</b> Status assumes a normal weekday unless you type a holiday below - verify with the exchange's official calendar.</p>
<div class="tbl"><table><tr><th>Exchange</th><th>Country</th><th>Local time</th><th>Status</th><th>Regular session (local)</th><th>Observe-only window</th><th>Next open</th><th>Currency</th></tr>
${EX.map(e=>{const s=status(e,now),no=s.s==='OPEN'?null:nextOpen(e,now),h=a=>String(a[0]).padStart(2,'0')+':'+String(a[1]).padStart(2,'0');const ob=M(e.o);const oe=ob+15;
return `<tr><td><b>${e.n}</b><br><small class="mut">${e.idx}</small></td><td>${e.c}<br><small class="mut">${e.tz}</small></td><td>${s.l.hm}</td><td><span class="gm-pill gm-${s.s.split(' ')[0]}">${s.s}</span>${s.why?`<br><small class="mut">${s.why}</small>`:''}</td><td>${h(e.o)}-${h(e.c2)}${e.lunch?`<br><small class="mut">break ${h(e.lunch[0])}-${h(e.lunch[1])}</small>`:''}${e.pre?`<br><small class="mut">pre ${h(e.pre)}</small>`:''}</td><td>${h(e.o)}-${String(Math.floor(oe/60)).padStart(2,'0')}:${String(oe%60).padStart(2,'0')}</td><td>${no?'in '+dur(no-now):'-'}</td><td>${e.cur}</td></tr>`}).join('')}</table></div>
<div class="card"><h3>Holidays you enter (kept in this browser)</h3><p class="help">Format <code>NSE:2026-12-25, US:2026-12-25</code> (ids: ${EX.map(e=>e.id).join(', ')}). Marked CLOSED. Half trading days are not modelled - the portal does not know them.</p><input id="gmHol" style="width:100%" value="${esc(g('glob_hols',''))}"><button class="btn sm" id="gmHolSave" style="margin-top:6px">Save</button></div>
<div class="card"><h3>Pre-market information</h3><p class="help">India: this portal's evening run and live runner provide NIFTY / BANK NIFTY and breadth (see Sectors & F&amp;O). US / Europe / Asia: only the indices already in the daily file (SPX, NDX, DJI, RUT, FTSE, DAX, CAC, NIKKEI, HSI, ...) with delayed free data. <b>Official pre-market advances/declines, GIFT NIFTY, futures and earnings calendars: DATA UNAVAILABLE</b> - they need a paid or broker data feed that is not connected. Nothing is estimated.</p></div>`}
function tDir(){const s=g('glob_dir',{adv:'',dec:'',bench:'',sect:''});const calc=()=>{const a=+s.adv,d=+s.dec;if(s.adv===''||s.dec===''||a+d<=0)return null;const b=(a-d)/(a+d);const bn=s.bench===''?null:+s.bench;const sc=s.sect;let bull=0,bear=0;if(b>.1)bull++;if(b<-.1)bear++;if(bn!=null){if(bn>0)bull++;if(bn<0)bear++}if(sc==='bull')bull++;if(sc==='bear')bear++;
  const cls=bull>=2&&bear===0?'BULLISH':bear>=2&&bull===0?'BEARISH':'NEUTRAL';return{b,cls,bull,bear}};const r=calc();
 return `<p class="help">Universal formula: <b>Breadth = (Advancing - Declining) / (Advancing + Declining)</b>. Type counts for <b>one exchange's own constituent universe</b> (never mix exchanges). The classifier needs agreement from at least two of: breadth beyond +/-0.10, benchmark direction, sector participation; conflicting or thin signals = NEUTRAL, and <b>no trade is forced on NEUTRAL</b>.</p>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px"><label>Advancing<input id="dA" type="number" value="${esc(s.adv)}"></label><label>Declining<input id="dD" type="number" value="${esc(s.dec)}"></label><label>Benchmark change %<input id="dB" type="number" step=".01" value="${esc(s.bench)}"></label><label>Leading sector<select id="dS"><option value="">unknown</option><option value="bull" ${s.sect==='bull'?'selected':''}>bullish</option><option value="bear" ${s.sect==='bear'?'selected':''}>bearish</option></select></label></div>
<div class="card" id="gmRes" style="margin-top:8px">${r?`<h3>${r.cls}</h3><p>Breadth = <b>${r.b.toFixed(3)}</b> · bullish signals ${r.bull} · bearish signals ${r.bear}. ${r.cls==='NEUTRAL'?'Signals conflict or are thin: <b>do not force a trade</b>.':''}</p>`:'<p class="mut">Enter advancing and declining counts to calculate.</p>'}</div>`}
function tSet(){const s=g('glob_set',{tf:5,obs:15,mode:'normalized',rv:0.8,rr:2,risk:1,dl:3,mt:5,mp:3});const f=(k,l,t='number',st='')=>`<label>${l}<input data-k="${k}" type="${t}" ${st} value="${esc(s[k])}"></label>`;
 return `<p class="help">Defaults for the universal five-minute low-volume pullback strategy, one set for every market. They are stored in this browser only and are read by the paper tools; they cannot place a real order.</p>
<div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px">${f('tf','Timeframe (min)')}${f('obs','Observation (min, no trades)')}<label>Volume mode<select data-k="mode"><option value="normalized" ${s.mode==='normalized'?'selected':''}>Normalized</option><option value="strict" ${s.mode==='strict'?'selected':''}>Strict (also below opening reference candle)</option></select></label>${f('rv','Relative-volume max','number','step=".05"')}${f('rr','Risk:reward 1:','number','step=".5"')}${f('risk','Max risk per trade %','number','step=".25"')}${f('dl','Daily loss limit %','number','step=".5"')}${f('mt','Max trades / day')}${f('mp','Max open positions')}</div><button class="btn sm" id="gmSetSave" style="margin-top:8px">Save settings</button>
<p class="help" style="margin-top:8px">Entry rule built into the engine: buy stop above the red pullback candle's high / stop below its low (sell mirror for bearish), target default 1:2, only completed candles, volume expansion required on the break.</p>`}
function tPerm(){const rows=['India live equity','India live options','International equity','International options','International futures','Other asset classes (forex, crypto, CFDs)'];
 return `<div class="danger"><b>Every live permission is DISABLED and cannot be switched on from this screen.</b> Live trading is enabled only in Live Trading Control, per market, after a verified broker login, your explicit authorisation, capital/loss limits and the kill switch. One market's permission never carries over to another. Paper trading can never route to a broker.</div>
<div class="tbl"><table><tr><th>Permission</th><th>State</th><th>What is still required</th></tr>${rows.map((r,i)=>`<tr><td>${r}</td><td><span class="gm-pill gm-CLOSED">DISABLED</span></td><td class="mut">${i<2?'Shoonya login by you + broker algo/static-IP eligibility + your authorisation':i<5?'An overseas broker connector (not built) + FEMA/LRS eligibility verified by you and the broker':'Legality, broker permission and funding route must be verified first - kept off'}</td></tr>`).join('')}</table></div>
<p class="help">Regulatory note: whether an Indian resident may trade overseas products depends on FEMA/RBI/LRS rules, the broker and the instrument. The portal does not assume it is allowed; confirm with your broker / a qualified adviser. This is not legal advice.</p>`}
function tRep(){const R=[
 ['Exchange clocks, time zones, DST, session/pre/post/lunch status','Done','Computed live in browser; holiday calendar is user-entered, no official calendar feed'],
 ['Universal market-direction formula (breadth) + classifier','Done','Takes typed counts; automatic feed only for India, not wired to this screen yet'],
 ['Strategy settings (one set for all markets)','Done','Stored locally; engine/lowvol.py implements the rules and is unit-tested'],
 ['Live-permission matrix, all disabled','Done','Display only by design'],
 ['Five-minute strategy on real 5-min candles','Partial','Engine + tests exist; needs a 5-min feed (Shoonya via your laptop runner for India)'],
 ['International pre-market data (advances/declines, futures, earnings)','Not built','Needs a paid or broker data feed - shown as DATA UNAVAILABLE'],
 ['Global sector scanning','Partial','India sectors done; US/Europe/Asia sector indices not fetched'],
 ['Global stock scanner for all exchanges','Partial','India (Nifty 500 + F&O) and a small US list; other exchanges not built'],
 ['Multi-market paper trading','Partial','India and US manual + automatic; Europe/Asia, futures and options outside India not built'],
 ['Multi-currency P&L with recorded rate and timestamp','Partial','INR and USD accounts exist; no FX-rate ledger'],
 ['Multiple broker connectors','Not built','Only Shoonya (India) via the laptop runner'],
 ['Live trading outside India','Not built','Disabled; no overseas broker connector'],
 ['Per-market backtests (2-5 years)','Not built','Needs historical 5-min data; daily-bar replay exists. No accuracy is claimed'],
 ['Reliability: stale-data block, reconciliation, audit','Partial','Stale-price block and kill switch exist in the runner; broker reconciliation not built']];
 return `<p class="help">An honest status list - a screen is not counted as finished unless the data and calculations behind it work.</p><div class="tbl"><table><tr><th>Requirement</th><th>Status</th><th>Detail / limitation</th></tr>${R.map(r=>`<tr><td>${r[0]}</td><td><b class="${r[1]==='Done'?'pos':r[1]==='Partial'?'':'neg'}">${r[1]}</b></td><td class="mut">${r[2]}</td></tr>`).join('')}</table></div>`}
R.global=function(){const el=$('#s-global');const T={over:tOver,dir:tDir,set:tSet,perm:tPerm,rep:tRep};
 el.innerHTML=`${css}<h1>Global Markets <span class="tag">PAPER</span></h1><p class="sub">One view of every supported exchange, the universal market-direction engine, and the control state for live trading. Educational paper tools; nothing here sends an order.</p>${tabs()}<div id="gmBody">${T[G.tab]()}</div>`;
 const wire=()=>{const b=$('#gmHolSave');if(b)b.onclick=()=>{p('glob_hols',$('#gmHol').value.trim());toast('Saved');R.global()};
  const d=$('#dA');if(d){const sv=()=>{p('glob_dir',{adv:$('#dA').value,dec:$('#dD').value,bench:$('#dB').value,sect:$('#dS').value});const tmp=document.createElement('div');tmp.innerHTML=tDir();$('#gmRes').innerHTML=tmp.querySelector('#gmRes').innerHTML};['dA','dD','dB'].forEach(i=>$('#'+i).oninput=sv);$('#dS').onchange=sv}
  const sb=$('#gmSetSave');if(sb)sb.onclick=()=>{const s={};$$('[data-k]',el).forEach(i=>s[i.dataset.k]=i.type==='number'?+i.value:i.value);p('glob_set',s);toast('Saved')}};
 $('#gmTabs').onclick=e=>{const b=e.target.closest('button');if(!b)return;G.tab=b.dataset.t;R.global()};wire()};
setInterval(()=>{if(!document.hidden&&(location.hash||'').slice(1)==='global'&&G.tab==='over'&&!document.activeElement?.matches('input,select'))R.global()},30000);
window.GLOBALMKT={status,nextOpen,EX};
})();
