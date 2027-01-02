/* MARKET SCANNERS - research screen (paper only). Reads api/scanners.json written by the evening run.
   Places no orders and has no link to the live runner. Account size / risk % are typed here and kept in this browser only. */
(function(){
'use strict';
SECTIONS.push(['scanners','Market Scanners','🔎']);
const um=MODULES.find(m=>m[0]==='univ');
if(um)um[3].push('scanners');else MODULES.splice(2,0,['univ','Sectors & F&O','🧭',['scanners']]);
if(!FILES.includes('scanners'))FILES.push('scanners');
SAFE_RERENDER.push('scanners');
const num=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const pct=x=>x==null||isNaN(x)?'—':`<span class="${x>0?'pos':x<0?'neg':''}">${x>0?'+':''}${num(x)}%</span>`;
const un=(what,why)=>`<div class="danger"><b>${esc(what)}: DATA UNAVAILABLE.</b> ${esc(why||'The evening (end-of-day) run has not produced this file yet.')} Nothing is estimated or filled in.</div>`;
const S={sel:'unusual_volume',view:'scan',sector:'',acct:null,risk:null,rr:2};
const g=(k,d)=>store.get(k,d);
const p=(k,v)=>store.set(k,v);
S.acct=g('scan_acct',100000);S.risk=g('scan_risk',1);S.rr=g('scan_rr',2);
const size=(plan)=>{if(!plan||!plan.risk_per_share)return null;const cash=S.acct*S.risk/100;const q=Math.floor(cash/plan.risk_per_share);return{q,risk:q*plan.risk_per_share,cost:q*plan.entry}};
const track=t=>{if(!t)return '';if(t.win_rate!=null)return `<b>${num(t.win_rate,1)}%</b> of ${t.cases} past cases moved the signal's way within 5 sessions (95% range ${num(t.ci_low,1)}–${num(t.ci_high,1)}%); average move in that direction ${pct(t.avg_5d_move_in_direction_pct)}`;
  if(t.avg_abs_move_5d_pct!=null)return `${t.cases} past cases; average absolute 5-session move ${num(t.avg_abs_move_5d_pct)}% (direction-neutral rule)`;return esc(t.note||'')};
R.scanners=function(){const el=$('#s-scanners'),D=API.scanners;
  if(!D||D.available===false)return el.innerHTML=`<h1>Market Scanners</h1>${un('Market scanners',D&&D.reason)}`;
  const b=D.breadth||{},sc=D.scanners.find(x=>x.id===S.sel)||D.scanners[0];
  const tabs=[['scan','Scanners'],['prep','Pre-market prep'],['movers','Gainers / losers'],['calc','Risk / reward calculator']];
  el.innerHTML=`<h1>Market Scanners <small class="mut">end-of-day · as of ${esc(D.as_of||'—')} · ${D.stocks_scanned} liquid stocks scanned (traded value ≥ ₹${D.min_traded_value_cr} Cr/day)</small></h1>
  <p class="sub">${esc(D.note||'')} Every rule is also tested on its own past signals, so you see how it really did before, not a promise.</p>
  <div class="grid g4"><div class="card"><small>Advancing / declining</small><b>▲ ${b.advances} / ▼ ${b.declines}</b><div class="mut">${b.pct_advancing==null?'':num(b.pct_advancing,1)+'% advancing · '+esc(b.reading||'')}</div></div>
  <div class="card"><small>A/D ratio</small><b>${b.ad_ratio==null?'—':num(b.ad_ratio)}</b></div>
  <div class="card"><small>New 52-week highs</small><b class="pos">${b.new_52w_highs}</b></div><div class="card"><small>New 52-week lows</small><b class="neg">${b.new_52w_lows}</b></div></div>
  <div class="uv-row">${tabs.map(([k,n])=>`<button class="btn sm ${S.view===k?'':'grey'}" data-v="${k}">${n}</button>`).join('')}</div>
  <div id="scBody"></div>
  <div class="card"><small class="mut"><b>Limits:</b> ${D.limits.map(esc).join(' ')}</small></div>`;
  $$('button[data-v]',el).forEach(x=>x.onclick=()=>{S.view=x.dataset.v;R.scanners()});
  const body=$('#scBody',el);
  if(S.view==='scan')scanView(body,D,sc);else if(S.view==='prep')prepView(body,D);else if(S.view==='movers')moversView(body,D);else calcView(body,D)};
function rowsTbl(rows,withPlan){return `<div class="uv-wrap"><table class="uv-tbl"><thead><tr><th class="l">Symbol</th><th>Price</th><th>% chg</th><th>Gap %</th><th>Rel vol</th><th>RSI</th><th>ATR %</th>${withPlan?'<th>Side</th><th>Entry</th><th>Stop</th><th>Target 1:'+S.rr+'</th><th>Qty</th><th>Risk ₹</th>':''}<th class="l">Sector</th></tr></thead><tbody>
  ${rows.map(r=>{const pl=r.plan,z=withPlan&&pl?size(pl):null,t=pl?(S.rr===3?pl.target_1_3:pl.target_1_2):null;return `<tr><td class="l"><b>${esc(r.symbol)}</b> <span class="mut">${esc(r.name!==r.symbol?r.name:'')}</span></td><td>${num(r.close)}</td><td>${pct(r.chg)}</td><td>${pct(r.gap)}</td><td>${r.relvol==null?'—':num(r.relvol)+'×'}</td><td>${num(r.rsi,0)}</td><td>${num(r.atr_pct)}</td>
  ${withPlan?(pl?`<td>${pl.side}</td><td>${num(pl.entry)}</td><td>${num(pl.stop)}</td><td>${num(t)}</td><td>${z?z.q:'—'}</td><td>${z?num(z.risk,0):'—'}</td>`:'<td colspan="5" class="mut">no plan (ATR missing)</td>'):''}<td class="l">${esc(r.sector||'—')}</td></tr>`}).join('')||'<tr><td class="l mut" colspan="13">No stock matches this rule in the latest data.</td></tr>'}</tbody></table></div>`}
function scanView(body,D,sc){
  body.innerHTML=`<div class="uv-row">${D.scanners.map(x=>`<button class="btn sm ${x.id===sc.id?'':'grey'}" data-s="${x.id}">${esc(x.name)} <span class="uv-pill ${x.direction>0?'b':x.direction<0?'r':''}">${x.count}</span></button>`).join('')}</div>
  <div class="card"><b>${esc(sc.name)}</b> — ${esc(sc.definition)}<br><small>Track record (last year, this stock list, before costs): ${track(sc.track_record)}</small></div>
  <p class="mut" style="font-size:12px">Entry/stop/target are a suggested paper plan: stop = 1.5 × ATR(14) from the close, target at ${S.rr}× the risk. Quantity uses your account size and risk % on the calculator tab. Showing the ${sc.rows.length} strongest of ${sc.count}.</p>${rowsTbl(sc.rows,true)}`;
  $$('button[data-s]',body).forEach(x=>x.onclick=()=>{S.sel=x.dataset.s;R.scanners()})}
function prepView(body,D){const by=id=>(D.scanners.find(x=>x.id===id)||{rows:[],count:0});
  body.innerHTML=`<div class="card">Overnight movers and 52-week extremes from the latest end-of-day data. Calendar events and news are on their own screens.</div>
  ${['gap_up','gap_down','new_high','new_low','unusual_volume'].map(id=>{const s=by(id),m=D.scanners.find(x=>x.id===id);return `<h3>${esc(m.name)} (${s.count})</h3>${rowsTbl(s.rows.slice(0,10),false)}`}).join('')}`}
function moversView(body,D){body.innerHTML=`<h3>Top gainers</h3>${rowsTbl(D.gainers,false)}<h3>Top losers</h3>${rowsTbl(D.losers,false)}`}
function calcView(body,D){
  body.innerHTML=`<div class="card"><b>Risk / reward and position size</b><div class="uv-row"><label>Account ₹ <input id="cAcct" type="number" min="0" value="${S.acct}"></label><label>Risk per trade % <input id="cRisk" type="number" step="0.1" min="0.1" max="5" value="${S.risk}"></label>
  <label>Reward:risk <select id="cRR"><option value="2" ${S.rr===2?'selected':''}>1:2</option><option value="3" ${S.rr===3?'selected':''}>1:3</option></select></label></div>
  <small class="mut">Quantity = (account × risk %) ÷ |entry − stop|. These numbers feed the Scanners tab. They are saved only in this browser.</small></div>
  <div class="card"><b>Try your own trade</b><div class="uv-row"><label>Entry <input id="tE" type="number" step="0.05"></label><label>Stop <input id="tS" type="number" step="0.05"></label><label>Target <input id="tT" type="number" step="0.05"></label></div><div id="tOut" class="mut">Enter entry, stop and target.</div></div>`;
  const ch=()=>{S.acct=Math.max(0,+$('#cAcct').value||0);S.risk=Math.min(5,Math.max(0.1,+$('#cRisk').value||1));S.rr=+$('#cRR').value;p('scan_acct',S.acct);p('scan_risk',S.risk);p('scan_rr',S.rr);calc()};
  ['cAcct','cRisk','cRR'].forEach(i=>$('#'+i).onchange=ch);
  const calc=()=>{const e=+$('#tE').value,s=+$('#tS').value,t=+$('#tT').value,o=$('#tOut');if(!e||!s||e===s){o.textContent='Enter entry and a stop that differs from it.';return}
    const r=Math.abs(e-s),q=Math.floor(S.acct*S.risk/100/r),rr=t?Math.abs(t-e)/r:null;o.innerHTML=`Risk per share ${num(r)} · quantity <b>${q}</b> · money at risk ₹${num(q*r,0)} · cost ₹${num(q*e,0)}${rr!=null?` · reward:risk <b>1:${num(rr)}</b>`:''}${q*e>S.acct?' <span class="neg">— cost is more than your account</span>':''}`};
  ['tE','tS','tT'].forEach(i=>$('#'+i).oninput=calc)}
})();
