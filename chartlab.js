/* CHART LAB - TradingView-style workspace built with plain SVG (no external library, no licence issues; works offline from the files your portal already has).
   Timeframes, bar replay, drawings, indicators, alerts, split charts (synced), options payoff + Greeks, sector heatmap + top movers, buy/sell volume estimate, exports.
   Pure maths lives in window.CLAB (unit-tested). Read-only: nothing here can place a real order. */
(function(){
'use strict';
// ---------------------------------------------------------------- pure maths
const sum=(a,i,j)=>{let s=0;for(let k=i;k<j;k++)s+=a[k];return s};
const SMA=(c,n)=>c.map((_,i)=>i+1<n?null:sum(c,i+1-n,i+1)/n);
const EMA=(c,n)=>{const k=2/(n+1);let e=null;return c.map((v,i)=>{if(i+1<n)return null;if(e==null)e=sum(c,0,n)/n;else e=v*k+e*(1-k);return e})};
const RSI=(c,n=14)=>{const o=c.map(()=>null);if(c.length<=n)return o;let g=0,l=0;for(let i=1;i<=n;i++){const d=c[i]-c[i-1];d>0?g+=d:l-=d}g/=n;l/=n;o[n]=l===0?100:100-100/(1+g/l);
 for(let i=n+1;i<c.length;i++){const d=c[i]-c[i-1];g=(g*(n-1)+Math.max(d,0))/n;l=(l*(n-1)+Math.max(-d,0))/n;o[i]=l===0?100:100-100/(1+g/l)}return o};
const MACD=(c,f=12,s=26,g=9)=>{const ef=EMA(c,f),es=EMA(c,s),m=c.map((_,i)=>ef[i]==null||es[i]==null?null:ef[i]-es[i]);const v=m.filter(x=>x!=null),sg=EMA(v,g);let k=0;const sig=m.map(x=>x==null?null:sg[k++]);return {macd:m,signal:sig,hist:m.map((x,i)=>x==null||sig[i]==null?null:x-sig[i])}};
const BOLL=(c,n=20,k=2)=>{const m=SMA(c,n);return {mid:m,up:m.map((x,i)=>{if(x==null)return null;const s=c.slice(i+1-n,i+1);return x+k*Math.sqrt(s.reduce((a,b)=>a+(b-x)**2,0)/n)}),lo:m.map((x,i)=>{if(x==null)return null;const s=c.slice(i+1-n,i+1);return x-k*Math.sqrt(s.reduce((a,b)=>a+(b-x)**2,0)/n)})}};
const VWAP=(h,l,c,v,day)=>{let pv=0,vv=0,d=null;return c.map((x,i)=>{if(day&&day[i]!==d){d=day[i];pv=0;vv=0}const t=(h[i]+l[i]+x)/3,w=v[i]||0;pv+=t*w;vv+=w;return vv?pv/vv:null})};
// aggregate candles into a bigger timeframe. cd = {d:[iso],o,h,l,c,v}; minutes bucket aligned to the exchange clock (IST), days/weeks/months by calendar
function resample(cd,tf){if(tf==='raw'||!tf)return cd;const key=i=>{const t=cd.d[i];
  if(/^\d+m$/.test(tf)||/^\d+h$/.test(tf)){const m=/h$/.test(tf)?parseInt(tf)*60:parseInt(tf);const mins=parseInt(t.slice(11,13))*60+parseInt(t.slice(14,16));return t.slice(0,10)+'|'+Math.floor((mins-555)/m)}
  if(tf==='1d')return t.slice(0,10);if(tf==='1w'){const x=new Date(t.slice(0,10)+'T00:00:00Z');const dow=(x.getUTCDay()+6)%7;x.setUTCDate(x.getUTCDate()-dow);return x.toISOString().slice(0,10)}
  if(tf==='1mo')return t.slice(0,7);return t};
 const o={d:[],o:[],h:[],l:[],c:[],v:[]};let last=null;for(let i=0;i<cd.d.length;i++){const k=key(i);if(k!==last){o.d.push(cd.d[i]);o.o.push(cd.o[i]);o.h.push(cd.h[i]);o.l.push(cd.l[i]);o.c.push(cd.c[i]);o.v.push(cd.v?cd.v[i]||0:0);last=k}else{const j=o.d.length-1;o.h[j]=Math.max(o.h[j],cd.h[i]);o.l[j]=Math.min(o.l[j],cd.l[i]);o.c[j]=cd.c[i];o.v[j]+=cd.v?cd.v[i]||0:0}}return o}
// Black-Scholes (no dividends). t in years, r, q=0, sigma as decimals
const N=x=>{const t=1/(1+0.2316419*Math.abs(x)),d=0.3989423*Math.exp(-x*x/2),p=d*t*(0.3193815+t*(-0.3565638+t*(1.781478+t*(-1.821256+t*1.330274))));return x>0?1-p:p};
const n=x=>Math.exp(-x*x/2)/Math.sqrt(2*Math.PI);
function bs(S,K,t,r,sg,type){if(t<=0||sg<=0){const iv=type==='C'?Math.max(S-K,0):Math.max(K-S,0);return {price:iv,delta:type==='C'?(S>K?1:0):(S<K?-1:0),gamma:0,theta:0,vega:0,rho:0}}
 const d1=(Math.log(S/K)+(r+sg*sg/2)*t)/(sg*Math.sqrt(t)),d2=d1-sg*Math.sqrt(t),e=Math.exp(-r*t);
 const price=type==='C'?S*N(d1)-K*e*N(d2):K*e*N(-d2)-S*N(-d1);
 return {price,delta:type==='C'?N(d1):N(d1)-1,gamma:n(d1)/(S*sg*Math.sqrt(t)),theta:(-(S*n(d1)*sg)/(2*Math.sqrt(t))+(type==='C'?-r*K*e*N(d2):r*K*e*N(-d2)))/365,vega:S*n(d1)*Math.sqrt(t)/100,rho:(type==='C'?K*t*e*N(d2):-K*t*e*N(-d2))/100}}
function iv(price,S,K,t,r,type){let lo=0.01,hi=5;for(let i=0;i<80;i++){const m=(lo+hi)/2;bs(S,K,t,r,m,type).price>price?hi=m:lo=m}return (lo+hi)/2}
// strategy payoff at expiry: legs = [{type:'C'|'P',side:+1|-1,K,prem,qty}]
function payoff(legs,S){return legs.reduce((a,L)=>a+L.side*L.qty*((L.type==='C'?Math.max(S-L.K,0):Math.max(L.K-S,0))-L.prem),0)}
function breakevens(legs,lo,hi,steps=4000){const o=[];let pv=payoff(legs,lo);for(let i=1;i<=steps;i++){const S=lo+(hi-lo)*i/steps,v=payoff(legs,S);if((pv<0&&v>=0)||(pv>0&&v<=0))o.push(+(S-(hi-lo)/steps*v/((v-pv)||1)).toFixed(2));pv=v}return o}
// buy/sell pressure ESTIMATE from candle shape (close location value). Not true bid/ask volume.
function pressure(o,h,l,c,v){const rg=h-l;const clv=rg>0?((c-l)-(h-c))/rg:0;const buy=v*(1+clv)/2;return {buy,sell:v-buy,delta:buy-(v-buy),clv}}
// alerts: rule = {kind:'cross_above'|'cross_below'|'rsi_above'|'rsi_below',x:number}
function checkAlert(rule,c,rsi,i){if(i<1)return false;if(rule.kind==='cross_above')return c[i-1]<rule.x&&c[i]>=rule.x;if(rule.kind==='cross_below')return c[i-1]>rule.x&&c[i]<=rule.x;
 if(rule.kind==='rsi_above')return rsi[i]!=null&&rsi[i-1]!=null&&rsi[i-1]<rule.x&&rsi[i]>=rule.x;if(rule.kind==='rsi_below')return rsi[i]!=null&&rsi[i-1]!=null&&rsi[i-1]>rule.x&&rsi[i]<=rule.x;return false}
// practice-trade journal stats
function stats(T){const w=T.filter(t=>t.pnl>0),l=T.filter(t=>t.pnl<=0);let eq=0,pk=0,dd=0;for(const t of T){eq+=t.pnl;pk=Math.max(pk,eq);dd=Math.min(dd,eq-pk)}
 return {trades:T.length,wins:w.length,win_rate:T.length?+(w.length/T.length*100).toFixed(1):null,net:+T.reduce((a,t)=>a+t.pnl,0).toFixed(2),gross_profit:+w.reduce((a,t)=>a+t.pnl,0).toFixed(2),gross_loss:+l.reduce((a,t)=>a+t.pnl,0).toFixed(2),max_drawdown:+dd.toFixed(2)}}
const csv=rows=>rows.map(r=>r.map(x=>{x=x==null?'':String(x);return /[",\n]/.test(x)?'"'+x.replace(/"/g,'""')+'"':x}).join(',')).join('\n');
window.CLAB={SMA,EMA,RSI,MACD,BOLL,VWAP,resample,bs,iv,payoff,breakevens,pressure,checkAlert,stats,csv};
if(typeof SECTIONS==='undefined')return; // unit tests load the maths only

// ---------------------------------------------------------------- screen
SECTIONS.push(['chartlab','Chart Lab','📈']);const um=MODULES.find(m=>m[0]==='univ');if(um)um[3].push('chartlab');
const f2=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const S={tab:'chart',sym:'NIFTY',tf:'1d',src:'1d',cd:null,err:'',layout:1,upto:null,speed:1,timer:null,ind:{sma:true,ema:false,rsi:false,macd:false,boll:false,vwap:false,fib:true,press:false},tool:null,draw:[],alerts:[],fired:[],trades:[],pos:null,pend:null,hist:0};
const TFS=[['1m','1m'],['5m','5m'],['15m','15m'],['1h','1h'],['1d','Daily'],['1w','Weekly'],['1mo','Monthly']];
const hotkeys={'1':'1m','5':'5m','3':'15m','h':'1h','d':'1d','w':'1w','m':'1mo'};
async function load(){S.err='';S.cd=null;const need=['1m','5m','15m','1h'].includes(S.tf)?(S.tf==='1m'?'1m':'5m'):'1d';S.src=need;
 try{if(need==='1d')S.cd=await candles(S.sym,'1d');else{let got=null;try{const r=await fetch(LIVE_URL+'/api/candles?sym='+encodeURIComponent(S.sym)+'&iv=5');const j=await r.json();if(j.n)got=j}catch(e){}if(!got)got=await candles(S.sym,need==='1m'?'1m':'5m');S.cd=got;S.src='5m'}}
 catch(e){S.err=`No ${S.tf} candle data for ${S.sym} (daily files cover the core instruments; 5-minute comes from the laptop runner on the day it records). Nothing is estimated.`}
 if(S.cd){const tfm={'1m':1,'5m':5,'15m':15,'1h':60}[S.tf];if(tfm&&tfm<5&&S.src==='5m'){S.cd=null;S.err='1-minute candles are not stored (only 5-minute from the runner and daily files).'}else{S.base=S.cd;S.cd=CLAB.resample(S.cd,S.tf==='5m'||S.tf==='1d'?'raw':S.tf);if(!S.cd.v)S.cd.v=S.cd.d.map(()=>0)}}
 S.upto=null;S.fired=[];clearInterval(S.timer);S.timer=null}
const view=()=>S.cd?(S.upto==null?S.cd.d.length:Math.min(S.upto,S.cd.d.length)):0;
function chartSvg(cd,id,w,h){const n=view(),W=w||900,H=h||360,pad=46,vh=50,ph=S.ind.rsi?60:0,mh=S.ind.macd?60:0,ch=H-vh-ph-mh-22,show=Math.min(n,120),s0=n-show;
 const c=cd.c.slice(0,n),hh=cd.h.slice(0,n),ll=cd.l.slice(0,n),vv=cd.v.slice(0,n);
 const sma=S.ind.sma?CLAB.SMA(c,20):null,ema=S.ind.ema?CLAB.EMA(c,50):null,bo=S.ind.boll?CLAB.BOLL(c):null,rsi=CLAB.RSI(c),mc=S.ind.macd?CLAB.MACD(c):null,vw=S.ind.vwap?CLAB.VWAP(hh,ll,c,vv,cd.d.slice(0,n).map(x=>x.slice(0,10))):null;
 const fa=S.ind.fib&&window.FIB?FIB.analyse({h:hh,l:ll,c},n):null;
 let hi=Math.max(...hh.slice(s0)),lo=Math.min(...ll.slice(s0));if(fa&&fa.ok){const r0=hi-lo||1;[...fa.above.slice(0,2),...fa.below.slice(0,2)].forEach(q=>{if(q.p>hi&&q.p<hi+r0*.5)hi=q.p;if(q.p<lo&&q.p>lo-r0*.5)lo=q.p})}
 const x=i=>pad+(i-s0+.5)*(W-pad-8)/Math.max(show,1),bw=(W-pad-8)/Math.max(show,1),y=p=>8+(hi-p)/(hi-lo||1)*ch,vm=Math.max(1,...vv.slice(s0));
 let o=`<svg id="${id}" viewBox="0 0 ${W} ${H}" style="width:100%;background:#0B1220" data-s0="${s0}">`;
 for(let k=0;k<=4;k++){const p=lo+(hi-lo)*k/4;o+=`<line x1="${pad}" x2="${W-8}" y1="${y(p)}" y2="${y(p)}" stroke="#1d2a44"/><text x="${pad-4}" y="${y(p)+3}" font-size="9" fill="#8aa0c4" text-anchor="end">${f2(p)}</text>`}
 for(let i=s0;i<n;i++){const up=c[i]>=cd.o[i],col=up?'#2FE39A':'#FF5C7A';o+=`<line x1="${x(i)}" x2="${x(i)}" y1="${y(hh[i])}" y2="${y(ll[i])}" stroke="${col}"/><rect x="${x(i)-bw*.32}" y="${y(Math.max(cd.o[i],c[i]))}" width="${bw*.64}" height="${Math.max(1,Math.abs(y(cd.o[i])-y(c[i])))}" fill="${col}"><title>${cd.d[i].slice(0,16)} O ${cd.o[i]} H ${hh[i]} L ${ll[i]} C ${c[i]} V ${cd.v[i]}</title></rect>`;
  if(vv[i]>0){if(S.ind.press){const p=CLAB.pressure(cd.o[i],hh[i],ll[i],c[i],vv[i]),bh=p.buy/vm*vh,sh=p.sell/vm*vh;o+=`<rect x="${x(i)-bw*.32}" y="${H-ph-mh-8-bh-sh}" width="${bw*.64}" height="${sh}" fill="#FF5C7A" opacity=".6"/><rect x="${x(i)-bw*.32}" y="${H-ph-mh-8-bh}" width="${bw*.64}" height="${bh}" fill="#2FE39A" opacity=".6"/>`}else o+=`<rect x="${x(i)-bw*.32}" y="${H-ph-mh-8-vv[i]/vm*vh}" width="${bw*.64}" height="${vv[i]/vm*vh}" fill="${col}" opacity=".4"/>`}}
 const line=(arr,col)=>{let d='';for(let i=s0;i<n;i++)if(arr[i]!=null)d+=(d?'L':'M')+x(i)+' '+y(arr[i]);return d?`<path d="${d}" fill="none" stroke="${col}" stroke-width="1.3"/>`:''};
 if(sma)o+=line(sma,'#FFC857');if(ema)o+=line(ema,'#38E1FF');if(vw)o+=line(vw,'#B388FF');if(bo)o+=line(bo.up,'#8aa0c4')+line(bo.mid,'#5b6b8c')+line(bo.lo,'#8aa0c4');
 if(fa&&fa.ok)o+=FIB.lines(fa,y,pad,W-8,[lo,hi]);
 for(const d of S.draw){if(d.sym!==S.sym)continue;const i1=d.i1-s0,i2=d.i2==null?null:d.i2-s0;if(d.t==='h'){o+=`<line x1="${pad}" x2="${W-8}" y1="${y(d.p1)}" y2="${y(d.p1)}" stroke="#38E1FF" stroke-dasharray="5 3"/><text x="${W-10}" y="${y(d.p1)-2}" font-size="9" fill="#38E1FF" text-anchor="end">${f2(d.p1)}</text>`}
  else if(d.t==='t'&&d.i2!=null){o+=`<line x1="${x(d.i1)}" y1="${y(d.p1)}" x2="${x(d.i2)}" y2="${y(d.p2)}" stroke="#FFC857" stroke-width="1.5"/>`}
  else if(d.t==='f'&&d.i2!=null){const up=d.p2>d.p1,rg=d.p2-d.p1;[0,.236,.382,.5,.618,.786,1,1.272,1.618].forEach(r=>{const p=d.p2-r*rg;if(p<lo||p>hi)return;o+=`<line x1="${x(Math.min(d.i1,d.i2))}" x2="${W-8}" y1="${y(p)}" y2="${y(p)}" stroke="#F4A261" opacity=".7"/><text x="${x(Math.min(d.i1,d.i2))+2}" y="${y(p)-2}" font-size="9" fill="#F4A261">${(r*100).toFixed(1)}% ${f2(p)}</text>`})}
  else if(d.t==='x'){o+=`<text x="${x(d.i1)}" y="${y(d.p1)}" font-size="11" fill="#fff">${esc(d.txt)}</text>`}}
 // practice trades
 S.trades.filter(t=>t.sym===S.sym).forEach(t=>{[['in',t.i_in,t.in,t.dir==='LONG'?'▲':'▼'],['out',t.i_out,t.out,'✕']].forEach(([k,i,p,m])=>{if(i==null||i<s0||i>=n)return;o+=`<text x="${x(i)}" y="${y(p)}" font-size="12" fill="${k==='in'?'#38E1FF':'#FFC857'}" text-anchor="middle">${m}</text>`})});
 if(S.pos&&S.pos.sym===S.sym){o+=`<line x1="${pad}" x2="${W-8}" y1="${y(S.pos.in)}" y2="${y(S.pos.in)}" stroke="#38E1FF" stroke-dasharray="2 2"/>`}
 let yb=H-ph-mh-4;
 if(S.ind.rsi){const y0=H-ph-mh+4,ry=v=>y0+(100-v)/100*(ph-12);o+=`<rect x="${pad}" y="${y0}" width="${W-pad-8}" height="${ph-12}" fill="none" stroke="#1d2a44"/><line x1="${pad}" x2="${W-8}" y1="${ry(70)}" y2="${ry(70)}" stroke="#FF5C7A" stroke-dasharray="2 3"/><line x1="${pad}" x2="${W-8}" y1="${ry(30)}" y2="${ry(30)}" stroke="#2FE39A" stroke-dasharray="2 3"/>`;let d='';for(let i=s0;i<n;i++)if(rsi[i]!=null)d+=(d?'L':'M')+x(i)+' '+ry(rsi[i]);o+=`<path d="${d}" fill="none" stroke="#FFC857"/><text x="${pad+2}" y="${y0+9}" font-size="9" fill="#8aa0c4">RSI 14 ${f2(rsi[n-1],1)}</text>`}
 if(mc){const y0=H-mh+6,vals=mc.hist.slice(s0).filter(v=>v!=null),mx=Math.max(1e-9,...vals.map(Math.abs)),my=v=>y0+(mh-14)/2-v/mx*(mh-14)/2;o+=`<text x="${pad+2}" y="${y0+8}" font-size="9" fill="#8aa0c4">MACD 12,26,9</text>`;for(let i=s0;i<n;i++)if(mc.hist[i]!=null)o+=`<rect x="${x(i)-bw*.3}" y="${Math.min(my(0),my(mc.hist[i]))}" width="${bw*.6}" height="${Math.abs(my(mc.hist[i])-my(0))}" fill="${mc.hist[i]>=0?'#2FE39A':'#FF5C7A'}" opacity=".7"/>`;let d='',d2='';for(let i=s0;i<n;i++){if(mc.macd[i]!=null)d+=(d?'L':'M')+x(i)+' '+my(mc.macd[i]);if(mc.signal[i]!=null)d2+=(d2?'L':'M')+x(i)+' '+my(mc.signal[i])}o+=`<path d="${d}" fill="none" stroke="#38E1FF"/><path d="${d2}" fill="none" stroke="#FFC857"/>`}
 return {svg:o+'</svg>',x,y,s0,hi,lo,fa,rsi,ch}}
function runAlerts(cd){const n=view(),c=cd.c.slice(0,n),rsi=CLAB.RSI(c);S.alerts.forEach((a,k)=>{if(a.sym!==S.sym)return;for(let i=Math.max(1,S.hist||1);i<n;i++){const key=k+'@'+i;if(!S.fired.some(f=>f.key===key)&&CLAB.checkAlert(a,c,rsi,i))S.fired.push({key,msg:`${S.sym} ${cd.d[i].slice(0,16)}: ${a.kind.replace('_',' ')} ${a.x} (close ${f2(c[i])})`})}})}
function tab(){return `<div class="row">${[['chart','Chart & replay'],['multi','Split charts'],['opt','Options payoff & Greeks'],['heat','Heatmap & movers'],['journal','Practice journal']].map(([k,t])=>`<button class="btn sm ${S.tab===k?'':'grey'}" data-t="${k}">${t}</button>`).join('')}</div>`}
function ctrl(){const cd=S.cd,n=view();return `<div class="uv-row"><b>Symbol</b><input id="lbSym" value="${esc(S.sym)}" style="width:120px"><select id="lbTf">${TFS.map(([k,t])=>`<option value="${k}" ${k===S.tf?'selected':''}>${t}</option>`).join('')}</select><button class="btn sm" id="lbGo">Load</button>
 <span class="mut">hotkeys: 5=5m 3=15m h=1h d=daily w=weekly m=monthly · space=play/pause · ←/→ step</span></div>
 <div class="row">${[['sma','SMA 20'],['ema','EMA 50'],['boll','Bollinger'],['vwap','VWAP'],['rsi','RSI'],['macd','MACD'],['fib','Auto Fib + S/R'],['press','Buy/sell estimate']].map(([k,t])=>`<label class="pill"><input type="checkbox" data-i="${k}" ${S.ind[k]?'checked':''}> ${t}</label>`).join('')}</div>
 <div class="row">Draw: ${[['t','Trendline'],['h','Horizontal'],['f','Fib retracement'],['x','Text']].map(([k,t])=>`<button class="btn sm ${S.tool===k?'':'grey'}" data-tool="${k}">${t}</button>`).join('')}<button class="btn sm grey" id="lbClr">Clear drawings</button><span class="mut">${S.tool?'click '+(S.tool==='t'||S.tool==='f'?'two points':'a point')+' on the chart':''}</span></div>
 ${cd?`<div class="row"><b>Replay</b><input type="date" id="lbFrom" value="${cd.d[Math.max(0,Math.min(S.upto==null?cd.d.length:S.upto,cd.d.length)-1)].slice(0,10)}"><button class="btn sm grey" id="lbJump">Jump to date</button><button class="btn sm grey" id="lbRs">⏮</button><button class="btn sm grey" id="lbPv">‹</button><button class="btn sm" id="lbPl">${S.timer?'⏸ pause':'▶ play'}</button><button class="btn sm grey" id="lbNx">›</button><button class="btn sm grey" id="lbEn">⏭</button><select id="lbSp">${[1,3,10].map(v=>`<option ${v===S.speed?'selected':''}>${v}</option>`).join('')}</select>×<span class="pill">${n} of ${cd.d.length} candles · ${cd.d[n-1].slice(0,16)}</span>
 <button class="btn sm grey" id="lbSave">Save session</button><label class="btn sm grey">Load session<input type="file" id="lbLoad" accept=".json" style="display:none"></label><button class="btn sm grey" id="lbPng">PNG</button><button class="btn sm grey" id="lbSvg">SVG</button></div>`:''}`}
function tradeBar(cd){if(!cd)return '';const n=view(),px=cd.c[n-1];return `<div class="row"><b>Practice order</b> <span class="pill">price ${f2(px)}</span><input id="lbQty" type="number" value="1" min="1" style="width:70px"><button class="btn sm" data-o="LONG" ${S.pos?'disabled':''}>Buy</button><button class="btn sm" data-o="SHORT" ${S.pos?'disabled':''}>Sell short</button><button class="btn sm grey" data-o="EXIT" ${S.pos?'':'disabled'}>Exit</button><span class="mut">${S.pos?`${S.pos.dir} ${S.pos.qty} @ ${f2(S.pos.in)} · open P&L ${f2((px-S.pos.in)*S.pos.qty*(S.pos.dir==='LONG'?1:-1))}`:'flat'} · practice only, never sent to a broker</span></div>
 <div class="row"><b>Alert</b><select id="lbAk"><option value="cross_above">price crosses above</option><option value="cross_below">price crosses below</option><option value="rsi_above">RSI crosses above</option><option value="rsi_below">RSI crosses below</option></select><input id="lbAx" type="number" step="any" style="width:100px" placeholder="level"><button class="btn sm" id="lbAdd">Add alert</button>${S.alerts.map((a,i)=>`<span class="pill">${esc(a.sym)} ${a.kind.replace('_',' ')} ${a.x} <a href="#" data-del="${i}">✕</a></span>`).join('')}</div>
 ${S.fired.length?`<div class="hl-box">${S.fired.slice(-5).map(f=>'🔔 '+esc(f.msg)).join('<br>')}</div>`:''}`}
let HOST=null;
function paint(){const el=$('#s-chartlab');if(!el)return;HOST=el;
 let body='';
 if(S.tab==='chart'||S.tab==='multi'){
  if(S.err)body+=`<div class="danger"><b>DATA UNAVAILABLE.</b> ${esc(S.err)}</div>`;
  else if(!S.cd)body+='<p class="mut">Loading…</p>';
  else{runAlerts(S.cd);
   if(S.tab==='chart'){const r=chartSvg(S.cd,'lbMain');S.geo=r;body+=`<div class="card" style="padding:6px">${r.svg}</div>${tradeBar(S.cd)}${r.fa&&FIB?FIB.table(r.fa):''}<p class="mut">Buy/sell estimate = volume split by where each candle closed inside its range. It is an estimate, not true bid/ask footprint data (the free feeds do not carry it).</p>`}
   else{const L=S.layout;body+=`<div class="row">Layout: ${[1,2,4,6,8].map(v=>`<button class="btn sm ${S.layout===v?'':'grey'}" data-lay="${v}">${v} chart${v>1?'s':''}</button>`).join('')}<span class="mut">all panes share the symbol, the replay position and the indicators</span></div><div style="display:grid;grid-template-columns:repeat(${L>=4?2:L},1fr);gap:6px">${Array.from({length:L},(_,k)=>{const tf=['1d','1w','1mo','5m','15m','1h','1d','1w'][k];return `<div class="card" style="padding:4px"><small class="mut">${esc(S.sym)} · ${tf}</small>${S.tf===tf?chartSvg(S.cd,'lbM'+k,600,260).svg:'<p class="mut" style="padding:18px">Pane uses the loaded timeframe ('+S.tf+'); switch Timeframe above to compare.</p>'}</div>`}).join('')}</div>`}}}
 else if(S.tab==='opt')body+=optHtml();
 else if(S.tab==='heat')body+=heatHtml();
 else body+=journalHtml();
 el.innerHTML=`<h1>Chart Lab <span class="tag PAPER">PRACTICE</span></h1><p class="sub">Replay, drawings, indicators, alerts, split charts, options maths and heatmap - all drawn here, nothing leaves this page.</p>${tab()}${S.tab==='chart'||S.tab==='multi'?ctrl():''}${body}`;wire(el)}
const OP={S:24000,K:24000,days:7,iv:15,r:6.5,type:'C',legs:[]};
function optHtml(){const t=OP.days/365,g=CLAB.bs(OP.S,OP.K,t,OP.r/100,OP.iv/100,OP.type);
 const legs=OP.legs.length?OP.legs:[],lo=OP.S*.9,hi=OP.S*1.1,pts=[];for(let i=0;i<=120;i++){const s=lo+(hi-lo)*i/120;pts.push([s,CLAB.payoff(legs,s)])}
 const ys=pts.map(p=>p[1]),mn=Math.min(0,...ys),mx=Math.max(0,...ys),W=700,H=220,X=s=>40+(s-lo)/(hi-lo)*(W-50),Y=v=>10+(mx-v)/((mx-mn)||1)*(H-30);
 const be=legs.length?CLAB.breakevens(legs,lo,hi):[];
 return `<div class="card"><h3>Black-Scholes calculator</h3><div class="uv-row">${[['S','Underlying'],['K','Strike'],['days','Days to expiry'],['iv','IV %'],['r','Rate %']].map(([k,t])=>`<label>${t} <input data-op="${k}" type="number" step="any" value="${OP[k]}" style="width:90px"></label>`).join('')}<select data-op="type"><option value="C" ${OP.type==='C'?'selected':''}>Call</option><option value="P" ${OP.type==='P'?'selected':''}>Put</option></select></div>
 <div class="row"><span class="pill">Price <b>${f2(g.price)}</b></span><span class="pill">Delta ${f2(g.delta,3)}</span><span class="pill">Gamma ${g.gamma.toFixed(5)}</span><span class="pill">Theta/day ${f2(g.theta)}</span><span class="pill">Vega/1% ${f2(g.vega)}</span><span class="pill">Rho/1% ${f2(g.rho)}</span></div>
 <p class="mut">You type the inputs. Live NSE option-chain quotes are licensed data and are not scraped; when the laptop runner has option quotes they appear in the Algo Cockpit, and you can paste a quoted premium below to get its implied volatility.</p>
 <div class="uv-row"><label>Quoted premium <input id="opPrem" type="number" step="any" style="width:90px"></label><button class="btn sm grey" id="opIv">Implied volatility</button><span id="opIvOut" class="pill">—</span></div></div>
 <div class="card"><h3>Strategy payoff at expiry</h3><div class="uv-row"><button class="btn sm" id="opAdd">Add this option as a leg</button> <button class="btn sm grey" data-pre="straddle">Long straddle</button><button class="btn sm grey" data-pre="bullcall">Bull call spread</button><button class="btn sm grey" data-pre="ironcondor">Iron condor</button><button class="btn sm grey" id="opClr">Clear</button><label>Qty <input id="opQty" type="number" value="1" style="width:60px"></label><label><input type="checkbox" id="opShort"> short</label></div>
 ${legs.length?`<div class="tbl"><table><tr><th>Leg</th><th>Strike</th><th>Premium</th><th>Qty</th></tr>${legs.map(l=>`<tr><td>${l.side>0?'Long':'Short'} ${l.type==='C'?'Call':'Put'}</td><td>${l.K}</td><td>${f2(l.prem)}</td><td>${l.qty}</td></tr>`).join('')}</table></div>
 <svg viewBox="0 0 ${W} ${H}" style="width:100%;background:#0B1220"><line x1="40" x2="${W-10}" y1="${Y(0)}" y2="${Y(0)}" stroke="#5b6b8c"/><path d="${pts.map((p,i)=>(i?'L':'M')+X(p[0])+' '+Y(p[1])).join('')}" fill="none" stroke="#38E1FF" stroke-width="2"/>${be.map(b=>`<circle cx="${X(b)}" cy="${Y(0)}" r="4" fill="#FFC857"/><text x="${X(b)}" y="${Y(0)-8}" font-size="10" fill="#FFC857" text-anchor="middle">BE ${f2(b)}</text>`).join('')}<text x="42" y="14" font-size="10" fill="#8aa0c4">max in view ${f2(mx)}</text><text x="42" y="${H-4}" font-size="10" fill="#8aa0c4">min in view ${f2(mn)} (per unit, premiums included)</text></svg><p class="mut">Break-evens (yellow): ${be.length?be.map(f2).join(', '):'none in ±10%'}.</p>`:'<p class="mut">Add legs to see the payoff and break-evens.</p>'}</div>`}
function heatHtml(){const D=API.sectors;if(!D||D.available===false)return `<div class="danger"><b>DATA UNAVAILABLE.</b> The sector file is not available yet (${esc((D&&D.reason)||'no evening run has produced it')}).</div>`;
 const rows=D.sectors.filter(s=>s.available);const all=[];rows.forEach(s=>(s.stocks||[]).forEach(x=>all.push({...x,sector:s.name})));
 const tot=rows.reduce((a,s)=>a+(s.constituents_with_data||1),0)||1,col=v=>v==null?'#2a3550':v>=0?`rgba(47,227,154,${Math.min(.9,.2+Math.abs(v)/3)})`:`rgba(255,92,122,${Math.min(.9,.2+Math.abs(v)/3)})`;
 const sorted=rows.slice().sort((a,b)=>(b.constituents_with_data||0)-(a.constituents_with_data||0));
 const g=all.filter(x=>x.chg!=null).sort((a,b)=>b.chg-a.chg);
 return `<div class="card"><h3>Sector heatmap <small class="mut">as of ${esc(D.as_of||'—')}</small></h3><div style="display:flex;flex-wrap:wrap;gap:3px">${sorted.map(s=>{const v=s.index_value!=null?s.index_change_pct:s.avg_change_pct;const w=Math.max(8,(s.constituents_with_data||1)/tot*100*1.6);return `<div style="flex:1 1 ${w}%;min-width:110px;padding:8px;background:${col(v)};border-radius:4px"><b>${esc(s.name)}</b><br>${v==null?'—':(v>=0?'+':'')+f2(v)+'%'}</div>`}).join('')}</div><p class="mut">Tile size = number of constituents with data (market-cap weights are not in the free feed). Colour = % change.</p></div>
 <div class="grid g2"><div class="card"><h3>Top gainers</h3><div class="tbl"><table><tr><th>Symbol</th><th>Sector</th><th>Price</th><th>%</th></tr>${g.slice(0,10).map(x=>`<tr><td><a href="#" data-sym="${esc(x.symbol)}">${esc(x.symbol)}</a></td><td>${esc(x.sector)}</td><td>${f2(x.close)}</td><td class="pos">+${f2(x.chg)}</td></tr>`).join('')}</table></div></div>
 <div class="card"><h3>Top losers</h3><div class="tbl"><table><tr><th>Symbol</th><th>Sector</th><th>Price</th><th>%</th></tr>${g.slice(-10).reverse().map(x=>`<tr><td><a href="#" data-sym="${esc(x.symbol)}">${esc(x.symbol)}</a></td><td>${esc(x.sector)}</td><td>${f2(x.close)}</td><td class="neg">${f2(x.chg)}</td></tr>`).join('')}</table></div></div></div>
 <div class="card"><h3>Watchlist (max 10)</h3><div class="uv-row"><input id="wlIn" placeholder="symbol" style="width:120px"><button class="btn sm" id="wlAdd">Add</button></div><div class="row">${(WL()).map(s=>{const x=all.find(q=>q.symbol===s);return `<span class="pill"><a href="#" data-sym="${esc(s)}">${esc(s)}</a> ${x&&x.chg!=null?(x.chg>=0?'+':'')+f2(x.chg)+'%':'—'} <a href="#" data-wd="${esc(s)}">✕</a></span>`}).join('')||'<span class="mut">empty</span>'}</div></div>`}
const WL=()=>{try{return JSON.parse(store.get('lab_wl')||'[]')}catch(e){return[]}};const WLset=a=>store.set('lab_wl',JSON.stringify(a.slice(0,10)));
function journalHtml(){const st=CLAB.stats(S.trades);return `<div class="card"><h3>Practice journal</h3><div class="row"><span class="pill">Trades ${st.trades}</span><span class="pill">Win rate ${st.win_rate==null?'—':st.win_rate+'%'}</span><span class="pill">Net ${f2(st.net)}</span><span class="pill">Gross profit ${f2(st.gross_profit)}</span><span class="pill">Gross loss ${f2(st.gross_loss)}</span><span class="pill">Max drawdown ${f2(st.max_drawdown)}</span></div>
 ${S.trades.length?`<div class="tbl"><table><tr><th>Symbol</th><th>Side</th><th>Qty</th><th>In</th><th>Out</th><th>P&amp;L</th></tr>${S.trades.map(t=>`<tr><td>${esc(t.sym)}</td><td>${t.dir}</td><td>${t.qty}</td><td>${f2(t.in)}</td><td>${f2(t.out)}</td><td>${f2(t.pnl)}</td></tr>`).join('')}</table></div>`:'<p class="mut">No practice trades yet - open Chart &amp; replay and use Buy / Sell / Exit while stepping.</p>'}
 <button class="btn sm grey" id="jCsv">Export trades CSV</button> <button class="btn sm grey" id="jClr">Clear journal</button><p class="mut">Practice trades are ideal-fill at the candle close with no charges; they teach timing, not real costs.</p></div>`}
const dl=(name,txt,mime)=>{const a=document.createElement('a');a.href='data:'+(mime||'text/plain')+';charset=utf-8,'+encodeURIComponent(txt);a.download=name;document.body.appendChild(a);a.click();a.remove()};
function wire(el){
 $$('[data-t]',el).forEach(b=>b.onclick=()=>{S.tab=b.dataset.t;paint()});
 $$('[data-i]',el).forEach(c=>c.onchange=()=>{S.ind[c.dataset.i]=c.checked;paint()});
 $$('[data-tool]',el).forEach(b=>b.onclick=()=>{S.tool=S.tool===b.dataset.tool?null:b.dataset.tool;S.pend=null;paint()});
 $$('[data-lay]',el).forEach(b=>b.onclick=()=>{S.layout=+b.dataset.lay;paint()});
 const g=id=>$(id,el);
 if(g('#lbGo'))g('#lbGo').onclick=async()=>{S.sym=g('#lbSym').value.trim().toUpperCase()||'NIFTY';S.tf=g('#lbTf').value;await load();paint()};
 if(g('#lbClr'))g('#lbClr').onclick=()=>{S.draw=S.draw.filter(d=>d.sym!==S.sym);paint()};
 const step=d=>{if(!S.cd)return;S.upto=Math.max(2,Math.min(S.cd.d.length,(S.upto==null?S.cd.d.length:S.upto)+d));paint()};
 const stop=()=>{clearInterval(S.timer);S.timer=null};
 if(g('#lbRs'))g('#lbRs').onclick=()=>{stop();S.upto=2;S.fired=[];paint()};if(g('#lbEn'))g('#lbEn').onclick=()=>{stop();S.upto=null;paint()};
 if(g('#lbPv'))g('#lbPv').onclick=()=>step(-1);if(g('#lbNx'))g('#lbNx').onclick=()=>step(1);
 if(g('#lbSp'))g('#lbSp').onchange=e=>{S.speed=+e.target.value;if(S.timer){stop();play()}};
 const play=()=>{if(S.upto==null||S.upto>=S.cd.d.length)S.upto=2;S.timer=setInterval(()=>{if(S.upto>=S.cd.d.length){stop();paint();return}S.upto++;paint()},1000/S.speed)};
 if(g('#lbPl'))g('#lbPl').onclick=()=>{if(S.timer){stop();paint()}else{play();paint()}};
 if(g('#lbJump'))g('#lbJump').onclick=()=>{const d=g('#lbFrom').value;let k=S.cd.d.findIndex(x=>x.slice(0,10)>=d);if(k<0)k=S.cd.d.length-1;S.upto=k+1;stop();paint()};
 if(g('#lbSave'))g('#lbSave').onclick=()=>dl('chartlab-session-'+S.sym+'.json',JSON.stringify({v:1,sym:S.sym,tf:S.tf,upto:S.upto,draw:S.draw,alerts:S.alerts,trades:S.trades,pos:S.pos,ind:S.ind}),'application/json');
 if(g('#lbLoad'))g('#lbLoad').onchange=e=>{const f=e.target.files[0];if(!f)return;const r=new FileReader();r.onload=async()=>{try{const j=JSON.parse(r.result);Object.assign(S,{sym:j.sym,tf:j.tf,draw:j.draw||[],alerts:j.alerts||[],trades:j.trades||[],pos:j.pos||null,ind:{...S.ind,...(j.ind||{})}});await load();S.upto=j.upto;paint();toast('Session loaded')}catch(x){toast('Not a Chart Lab session file')}};r.readAsText(f)};
 const svgOut=()=>{const s=$('#lbMain',el);return s?new XMLSerializer().serializeToString(s):null};
 if(g('#lbSvg'))g('#lbSvg').onclick=()=>{const s=svgOut();if(s)dl('chart-'+S.sym+'.svg',s,'image/svg+xml')};
 if(g('#lbPng'))g('#lbPng').onclick=()=>{const s=svgOut();if(!s)return;const img=new Image();img.onload=()=>{const c=document.createElement('canvas');c.width=1800;c.height=720;const x=c.getContext('2d');x.fillStyle='#0B1220';x.fillRect(0,0,c.width,c.height);x.drawImage(img,0,0,c.width,c.height);const a=document.createElement('a');a.href=c.toDataURL('image/png');a.download='chart-'+S.sym+'.png';a.click()};img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(s)};
 // chart clicks: drawing + nothing else
 const svg=$('#lbMain',el);if(svg&&S.geo){svg.onclick=e=>{if(!S.tool)return;const r=svg.getBoundingClientRect(),vb=svg.viewBox.baseVal,px=(e.clientX-r.left)/r.width*vb.width,py=(e.clientY-r.top)/r.height*vb.height,n=view(),show=Math.min(n,120),bw=(vb.width-46-8)/show,i=Math.max(S.geo.s0,Math.min(n-1,Math.round(S.geo.s0+(px-46)/bw-.5))),p=S.geo.hi-(py-8)/S.geo.ch*(S.geo.hi-S.geo.lo);
  if(S.tool==='h')S.draw.push({t:'h',sym:S.sym,p1:p});else if(S.tool==='x'){const t=prompt('Text');if(t)S.draw.push({t:'x',sym:S.sym,i1:i,p1:p,txt:t})}
  else if(!S.pend)S.pend={i1:i,p1:p};else{S.draw.push({t:S.tool,sym:S.sym,i1:S.pend.i1,p1:S.pend.p1,i2:i,p2:p});S.pend=null}
  paint()}}
 $$('[data-o]',el).forEach(b=>b.onclick=()=>{const n=view(),px=S.cd.c[n-1],q=Math.max(1,+g('#lbQty').value||1),o=b.dataset.o;
  if(o==='EXIT'&&S.pos){const p=S.pos,pnl=(px-p.in)*p.qty*(p.dir==='LONG'?1:-1);S.trades.push({...p,out:px,i_out:n-1,pnl:+pnl.toFixed(2)});S.pos=null}else if(o!=='EXIT'&&!S.pos)S.pos={sym:S.sym,dir:o,qty:q,in:px,i_in:n-1};paint()});
 if(g('#lbAdd'))g('#lbAdd').onclick=()=>{const x=parseFloat(g('#lbAx').value);if(isNaN(x))return toast('Type a level');S.alerts.push({sym:S.sym,kind:g('#lbAk').value,x});paint()};
 $$('[data-del]',el).forEach(a=>a.onclick=e=>{e.preventDefault();S.alerts.splice(+a.dataset.del,1);paint()});
 $$('[data-op]',el).forEach(i=>i.onchange=()=>{const k=i.dataset.op;OP[k]=k==='type'?i.value:parseFloat(i.value);paint()});
 if(g('#opIv'))g('#opIv').onclick=()=>{const p=parseFloat(g('#opPrem').value);if(!(p>0))return;g('#opIvOut').textContent='IV '+f2(CLAB.iv(p,OP.S,OP.K,OP.days/365,OP.r/100,OP.type)*100)+'%'};
 if(g('#opAdd'))g('#opAdd').onclick=()=>{const q=parseFloat(g('#opQty').value)||1,sh=g('#opShort').checked;OP.legs.push({type:OP.type,side:sh?-1:1,K:OP.K,prem:CLAB.bs(OP.S,OP.K,OP.days/365,OP.r/100,OP.iv/100,OP.type).price,qty:q});paint()};
 if(g('#opClr'))g('#opClr').onclick=()=>{OP.legs=[];paint()};
 $$('[data-pre]',el).forEach(b=>b.onclick=()=>{const t=OP.days/365,pr=(ty,K)=>CLAB.bs(OP.S,K,t,OP.r/100,OP.iv/100,ty).price,s=Math.round(OP.S/50)*50,L=(ty,side,K)=>({type:ty,side,K,prem:pr(ty,K),qty:1});
  OP.legs=b.dataset.pre==='straddle'?[L('C',1,s),L('P',1,s)]:b.dataset.pre==='bullcall'?[L('C',1,s),L('C',-1,s+200)]:[L('P',1,s-300),L('P',-1,s-150),L('C',-1,s+150),L('C',1,s+300)];paint()});
 $$('[data-sym]',el).forEach(a=>a.onclick=async e=>{e.preventDefault();S.sym=a.dataset.sym;S.tab='chart';await load();paint()});
 if(g('#wlAdd'))g('#wlAdd').onclick=()=>{const v=g('#wlIn').value.trim().toUpperCase();if(v){WLset([...new Set([...WL(),v])]);paint()}};
 $$('[data-wd]',el).forEach(a=>a.onclick=e=>{e.preventDefault();WLset(WL().filter(x=>x!==a.dataset.wd));paint()});
 if(g('#jCsv'))g('#jCsv').onclick=()=>dl('practice-trades.csv',CLAB.csv([['symbol','side','qty','entry','exit','pnl'],...S.trades.map(t=>[t.sym,t.dir,t.qty,t.in,t.out,t.pnl])]),'text/csv');
 if(g('#jClr'))g('#jClr').onclick=()=>{S.trades=[];S.pos=null;paint()}}
document.addEventListener('keydown',e=>{if((location.hash||'').slice(1)!=='chartlab'||/INPUT|SELECT|TEXTAREA/.test((e.target||{}).tagName||''))return;const k=e.key;
 if(hotkeys[k.toLowerCase()]&&S.tab==='chart'){S.tf=hotkeys[k.toLowerCase()];load().then(paint)}else if(k===' '){e.preventDefault();const b=$('#lbPl');b&&b.click()}else if(k==='ArrowRight'){const b=$('#lbNx');b&&b.click()}else if(k==='ArrowLeft'){const b=$('#lbPv');b&&b.click()}});
R.chartlab=async function(){if(!S.cd&&!S.err)await load();paint()};
})();
