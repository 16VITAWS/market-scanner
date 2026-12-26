/* CHARTS WORKSPACE - TradingView-style multi-chart screen drawn with plain SVG (no licence, no outside library).
   Top bar: add chart (no limit), columns, sync timeframe, saved layouts. Left bar: drawing tools (trend, ray, horizontal, vertical, rectangle,
   parallel channel, Fibonacci, measure, arrow, text, eraser), magnet, stay-in-drawing, lock, undo, clear. Every chart has its own symbol,
   timeframe, chart type (candles, bars, line, area, Heikin-Ashi) and indicators (volume, SMA, EMA, Bollinger, VWAP, RSI, MACD, auto Fibonacci + S/R).
   Scroll wheel zooms, drag pans, crosshair shows the candle. Right bar: watchlist. Read-only: nothing here can place an order.
   Pure helpers are exported as window.WSK and unit-tested. */
(function(){
'use strict';
// ---------------------------------------------------------------- pure helpers
function heikin(cd){const n=cd.d.length,o=[],h=[],l=[],c=[];for(let i=0;i<n;i++){const cc=(cd.o[i]+cd.h[i]+cd.l[i]+cd.c[i])/4,oo=i?(o[i-1]+c[i-1])/2:(cd.o[i]+cd.c[i])/2;c.push(cc);o.push(oo);h.push(Math.max(cd.h[i],oo,cc));l.push(Math.min(cd.l[i],oo,cc))}return{d:cd.d,o,h,l,c,v:cd.v}}
// last bar index whose time string is <= t (strings are ISO so they sort)
function idxOf(d,t){let lo=0,hi=d.length-1,r=0;while(lo<=hi){const m=(lo+hi)>>1;if(d[m]<=t){r=m;lo=m+1}else hi=m-1}return r}
function distSeg(px,py,x1,y1,x2,y2){const dx=x2-x1,dy=y2-y1,L=dx*dx+dy*dy;let t=L?((px-x1)*dx+(py-y1)*dy)/L:0;t=Math.max(0,Math.min(1,t));return Math.hypot(px-(x1+t*dx),py-(y1+t*dy))}
const NEED={t:2,ray:2,arr:2,m:2,rect:2,f:2,ch:3,h:1,v:1,x:1};   // points each drawing tool needs
function snapPrice(cd,i,p,tol){const q=[cd.o[i],cd.h[i],cd.l[i],cd.c[i]];let b=p,bd=Infinity;for(const v of q){const d=Math.abs(v-p);if(d<bd){bd=d;b=v}}return bd<=tol?b:p}
function zoomRange(n,nv,to,dir){const nn=Math.max(10,Math.min(n,Math.round(nv*(dir>0?1.25:0.8))));const e=Math.max(nn,Math.min(n,to==null?n:to));return{nv:nn,to:e>=n?null:e}}
window.WSK={heikin,idxOf,distSeg,NEED,snapPrice,zoomRange};
if(typeof SECTIONS==='undefined')return;

// ---------------------------------------------------------------- state
const f2=(x,d=2)=>x==null||isNaN(x)?'—':Number(x).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const TFS=[['1m','1 min'],['3m','3 min'],['5m','5 min'],['15m','15 min'],['30m','30 min'],['1h','1 hour'],['1d','Daily'],['1w','Weekly'],['1mo','Monthly']];
const isIntra=tf=>/^\d+(m|h)$/.test(tf),tfMin=tf=>tf==='1h'?60:parseInt(tf,10),isContract=s=>/^(OPT|FUT) /.test(String(s||''));
const IST=19800;
const TYPES=[['candle','Candles'],['bars','Bars'],['line','Line'],['area','Area'],['ha','Heikin-Ashi']];
const TOOLS=[['cur','↖','Cursor: drag to move, wheel to zoom'],['t','⟋','Trendline (2 clicks)'],['ray','↗','Ray (2 clicks)'],['h','―','Horizontal line (1 click)'],['v','│','Vertical line (1 click)'],['rect','▭','Rectangle (2 clicks)'],['ch','⫽','Parallel channel (3 clicks)'],['f','𝔽','Fibonacci retracement (2 clicks)'],['m','📏','Measure price, % and bars (2 clicks)'],['arr','➚','Arrow (2 clicks)'],['x','T','Text note (1 click)'],['er','⌫','Eraser: click a drawing']];
const IND=[['vol','Volume'],['sma','SMA'],['ema','EMA'],['boll','Bollinger'],['vwap','VWAP'],['rsi','RSI'],['macd','MACD'],['fib','Auto Fib + S/R']];
let uid=0;
const newPane=(o)=>Object.assign({id:'p'+(++uid)+'_'+Date.now().toString(36),sym:'NIFTY',tf:'1d',type:'candle',ind:{vol:true,sma:true,ema:false,boll:false,vwap:false,rsi:false,macd:false,fib:false},smaN:20,emaN:50,n:110,to:null,cd:null,err:'',draw:[],pend:null,h:null,wide:false,hz:null,src:'',mk:null,ln:null},o||{});
const S={panes:[],cols:0,tool:'cur',magnet:true,stay:false,lock:false,syncTf:false,active:0,max:null,wl:true,ready:false,lay:{}};
const sget=(k,d)=>{try{const v=store.get(k);return v==null?d:(typeof v==='string'?JSON.parse(v):v)}catch(e){return d}};
function restore(){if(S.ready)return;S.ready=true;const o=sget('ws_v1',null);
  if(o&&o.panes&&o.panes.length){S.panes=o.panes.map(p=>newPane(p));S.cols=o.cols||0;S.syncTf=!!o.syncTf;S.magnet=o.magnet!==false;S.lock=!!o.lock}
  else S.panes=[newPane()];S.lay=sget('ws_layouts',{})||{}}
const ser=()=>({panes:S.panes.map(p=>({sym:p.sym,tf:p.tf,type:p.type,ind:p.ind,smaN:p.smaN,emaN:p.emaN,n:p.n,draw:p.draw,wide:p.wide,hz:p.hz})),cols:S.cols,syncTf:S.syncTf,magnet:S.magnet,lock:S.lock});
let saveT=null;const save=()=>{clearTimeout(saveT);saveT=setTimeout(()=>{try{store.set('ws_v1',JSON.stringify(ser()))}catch(e){}},300)};

// ---------------------------------------------------------------- data
function dstr(ts){return new Date((ts+IST)*1000).toISOString().slice(0,19)}
function aggMin(cs,n){const o={n:0,date:'',ts:[],d:[],o:[],h:[],l:[],c:[],v:[],vmiss:[],source:'Shoonya 1-minute history + live ticks'};let cur=null;
  for(const r of cs){const ts=+r[0];if(!isFinite(ts)||r[1]==null)continue;const day=Math.floor((ts+IST)/86400)*86400-IST,open=day+33300,b=n<=1?ts:open+Math.floor((ts-open)/(n*60))*n*60;
    if(!cur||cur.b!==b){cur={b,o:r[1],h:r[2],l:r[3],c:r[4],v:r[5]||0,m:r[5]==null};o.ts.push(b);o.d.push(dstr(b));o.o.push(cur.o);o.h.push(cur.h);o.l.push(cur.l);o.c.push(cur.c);o.v.push(cur.v);o.vmiss.push(cur.m)}
    else{const k=o.ts.length-1;cur.h=Math.max(cur.h,r[2]);cur.l=Math.min(cur.l,r[3]);cur.c=r[4];cur.v+=r[5]||0;if(r[5]==null)cur.m=true;o.h[k]=cur.h;o.l[k]=cur.l;o.c[k]=cur.c;o.v[k]=cur.v;o.vmiss[k]=cur.m}}
  o.n=o.d.length;o.date=o.d.length?o.d[o.d.length-1].slice(0,10):'';return o}
const RC={};
function runnerMin(sym){const c=RC[sym];if(c&&Date.now()-c.at<1200)return c.p;
  const p=(async()=>{try{const ctl=new AbortController(),t=setTimeout(()=>ctl.abort(),4000);const r=await fetch(LIVE_URL+'/api/candles?sym='+encodeURIComponent(sym),{signal:ctl.signal});clearTimeout(t);if(!r.ok)return null;const j=await r.json();return j&&j.candles&&j.candles.length?j:null}catch(e){return null}})();
  RC[sym]={at:Date.now(),p};return p}
function badge(P){if(P.src==='live')return `<span class="wsBg ok">● LIVE · last tick ${E(P.tick||'—')}</span>`;
  if(P.src==='lost')return '<span class="wsBg bad">RUNNER OFFLINE · not updating</span>';
  if(P.src==='delayed')return '<span class="wsBg warn">DELAYED · published file, not live</span>';
  if(P.src==='eod')return '<span class="wsBg warn">END-OF-DAY file</span>';return ''}
function updBadge(P){const el=$('#s-charts'),b=el&&el.querySelector('#bd_'+P.id);if(b)b.innerHTML=badge(P)}
async function loadPane(P){P.err='';P.cd=null;P.mk=null;P.ln=null;P.src='';
  try{if(!isIntra(P.tf)){if(isContract(P.sym))throw new Error('contract');let cd=await candles(P.sym,'1d');P.cd=P.tf==='1d'?cd:CLAB.resample(cd,P.tf);P.src='eod'}
   else{const j=await runnerMin(P.sym);
     if(j){P.cd=aggMin(j.candles,tfMin(P.tf));P.mk=j.markers||[];P.ln=j.lines||[];P.src='live';P.tick=j.last_tick;P.at=Date.now()}
     else if(!isContract(P.sym)&&tfMin(P.tf)>=5){try{const got=await candles(P.sym,'5m');P.cd=tfMin(P.tf)===5?got:CLAB.resample(got,P.tf);P.src='delayed'}catch(e){}}}
   if(!P.cd||!P.cd.d||!P.cd.d.length)throw new Error('empty')}
  catch(e){P.cd=null;P.err=isIntra(P.tf)?`No live ${P.tf} candles for ${P.sym}: the laptop runner is not reachable or has no ticks for it yet. Start VISION-LIVE.bat and log in to Shoonya. Nothing is estimated.`:isContract(P.sym)?`${P.sym} is a futures/options contract: it has no daily file. Pick a minute timeframe. Nothing is estimated.`:`No daily candle file for ${P.sym}. Nothing is estimated.`}}

// ---------------------------------------------------------------- one chart
function geom(P){const cd=P.type==='ha'?(P.ha||(P.ha=heikin(P.cd))):P.cd,n=cd.d.length,nv=Math.max(10,Math.min(P.n,n)),e=P.to==null?n:Math.max(nv,Math.min(n,P.to)),s0=e-nv;
  const W=900,H=P.h||400,pl=6,pr=58,bw=(W-pl-pr)/nv,vh=P.ind.vol?42:0,rh=P.ind.rsi?58:0,mh=P.ind.macd?58:0,bot=22,ph=H-vh-rh-mh-bot-8;
  let hi=-Infinity,lo=Infinity;for(let i=s0;i<e;i++){hi=Math.max(hi,cd.h[i]);lo=Math.min(lo,cd.l[i])}if(!isFinite(hi)){hi=1;lo=0}const pad=(hi-lo)*.06||1;hi+=pad;lo-=pad;
  const x=i=>pl+(i-s0+.5)*bw,y=p=>6+(hi-p)/(hi-lo)*ph;
  return{cd,n,nv,e,s0,W,H,pl,pr,bw,vh,rh,mh,bot,ph,hi,lo,x,y,inv:py=>hi-(py-6)/ph*(hi-lo),ix:px=>Math.max(0,Math.min(n-1,Math.round((px-pl)/bw+s0-.5)))}}
function pxPts(P,g,d){return d.pts.map(q=>({x:g.x(idxOf(P.cd.d,q.t)),y:g.y(q.p),p:q.p,i:idxOf(P.cd.d,q.t)}))}
function shape(P,g,d,col){const a=pxPts(P,g,d),R=g.W-g.pr;let o='',segs=[];const L=(x1,y1,x2,y2,c,dash)=>{segs.push([x1,y1,x2,y2]);o+=`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c||col}" stroke-width="1.5" ${dash?`stroke-dasharray="${dash}"`:''}/>`};
  if(d.t==='t'||d.t==='arr'||d.t==='ray'||d.t==='m'){if(a.length<2)return{o,segs};let [p,q]=a;if(d.t==='ray'&&q.x!==p.x){const k=(R-p.x)/(q.x-p.x);q={x:R,y:p.y+(q.y-p.y)*k}}
    L(p.x,p.y,q.x,q.y,d.t==='m'?'#B388FF':col,d.t==='m'?'4 3':null);
    if(d.t==='arr'){const ang=Math.atan2(q.y-p.y,q.x-p.x);o+=`<path d="M${q.x} ${q.y} L${q.x-9*Math.cos(ang-.45)} ${q.y-9*Math.sin(ang-.45)} L${q.x-9*Math.cos(ang+.45)} ${q.y-9*Math.sin(ang+.45)}Z" fill="${col}"/>`}
    if(d.t==='m'){const dp=d.pts[1].p-d.pts[0].p,pc=d.pts[0].p?dp/d.pts[0].p*100:0,bars=Math.abs(a[1].i-a[0].i);o+=`<rect x="${a[1].x+6}" y="${a[1].y-16}" width="150" height="16" rx="3" fill="#1b2438"/><text x="${a[1].x+10}" y="${a[1].y-4}" font-size="10" fill="${dp>=0?'#2FE39A':'#FF5C7A'}">${dp>=0?'+':''}${f2(dp)} (${dp>=0?'+':''}${f2(pc)}%) · ${bars} bars</text>`}}
  else if(d.t==='h'&&a[0]){L(g.pl,a[0].y,R,a[0].y,col,'5 3');o+=`<text x="${R+3}" y="${a[0].y+3}" font-size="9" fill="${col}">${f2(d.pts[0].p)}</text>`}
  else if(d.t==='v'&&a[0])L(a[0].x,0,a[0].x,g.H-g.bot,col,'5 3');
  else if(d.t==='rect'&&a.length>1){const[p,q]=a;L(p.x,p.y,q.x,p.y);L(q.x,p.y,q.x,q.y);L(q.x,q.y,p.x,q.y);L(p.x,q.y,p.x,p.y);o+=`<rect x="${Math.min(p.x,q.x)}" y="${Math.min(p.y,q.y)}" width="${Math.abs(q.x-p.x)}" height="${Math.abs(q.y-p.y)}" fill="${col}" opacity=".08"/>`}
  else if(d.t==='ch'&&a.length>2){const[p,q,r]=a;L(p.x,p.y,q.x,q.y);const k=q.x!==p.x?(q.y-p.y)/(q.x-p.x):0,off=r.y-(p.y+k*(r.x-p.x));L(p.x,p.y+off,q.x,q.y+off);L(p.x,p.y+off/2,q.x,q.y+off/2,col,'3 3')}
  else if(d.t==='f'&&a.length>1){const[p,q]=a,rg=d.pts[1].p-d.pts[0].p;[0,.236,.382,.5,.618,.786,1,1.272,1.618].forEach(r=>{const pr=d.pts[1].p-r*rg,yy=g.y(pr);if(yy<0||yy>g.H-g.bot)return;L(Math.min(p.x,q.x),yy,R,yy,'#F4A261','');o+=`<text x="${Math.min(p.x,q.x)+2}" y="${yy-2}" font-size="9" fill="#F4A261">${(r*100).toFixed(1)}% ${f2(pr)}</text>`})}
  else if(d.t==='x'&&a[0]){o+=`<text x="${a[0].x}" y="${a[0].y}" font-size="12" fill="#fff">${E(d.txt)}</text>`;segs.push([a[0].x,a[0].y-10,a[0].x+Math.max(20,(d.txt||'').length*7),a[0].y-10]);}
  return{o,segs}}
function svgOf(P){const g=geom(P),cd=g.cd,{s0,e,x,y,W,H,pl,pr,bw,vh,rh,mh,bot,ph}=g,R=W-pr;P.g=g;
  let o=`<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;background:#0B1220;touch-action:none;cursor:${S.tool==='cur'?'crosshair':'cell'}" data-pane="${P.id}">`;
  for(let k=0;k<=5;k++){const p=g.lo+(g.hi-g.lo)*k/5;o+=`<line x1="${pl}" x2="${R}" y1="${y(p)}" y2="${y(p)}" stroke="#16223a"/><text x="${R+4}" y="${y(p)+3}" font-size="10" fill="#8aa0c4">${f2(p)}</text>`}
  const tk=5;for(let k=0;k<=tk;k++){const i=Math.min(e-1,s0+Math.round((e-s0-1)*k/tk)),t=cd.d[i]||'';o+=`<text x="${x(i)}" y="${H-6}" font-size="9" fill="#8aa0c4" text-anchor="middle">${E(P.tf==='1d'||P.tf==='1w'||P.tf==='1mo'?t.slice(2,10):t.slice(5,16).replace('T',' '))}</text>`}
  const up=i=>cd.c[i]>=cd.o[i];
  if(P.type==='line'||P.type==='area'){let d='';for(let i=s0;i<e;i++)d+=(d?'L':'M')+x(i)+' '+y(cd.c[i]);if(P.type==='area')o+=`<path d="${d}L${x(e-1)} ${y(g.lo)}L${x(s0)} ${y(g.lo)}Z" fill="#38E1FF" opacity=".12"/>`;o+=`<path d="${d}" fill="none" stroke="#38E1FF" stroke-width="1.6"/>`}
  else for(let i=s0;i<e;i++){const col=up(i)?'#2FE39A':'#FF5C7A',xi=x(i);o+=`<line x1="${xi}" x2="${xi}" y1="${y(cd.h[i])}" y2="${y(cd.l[i])}" stroke="${col}"/>`;
    if(P.type==='bars')o+=`<line x1="${xi-bw*.35}" x2="${xi}" y1="${y(cd.o[i])}" y2="${y(cd.o[i])}" stroke="${col}"/><line x1="${xi}" x2="${xi+bw*.35}" y1="${y(cd.c[i])}" y2="${y(cd.c[i])}" stroke="${col}"/>`;
    else o+=`<rect x="${xi-bw*.34}" y="${y(Math.max(cd.o[i],cd.c[i]))}" width="${bw*.68}" height="${Math.max(1,Math.abs(y(cd.o[i])-y(cd.c[i])))}" fill="${col}"/>`}
  if(P.ind.vol&&cd.v){const vm=Math.max(1,...cd.v.slice(s0,e).map(v=>v||0)),yb=H-bot-rh-mh;for(let i=s0;i<e;i++){const v=cd.v[i]||0;o+=`<rect x="${x(i)-bw*.34}" y="${yb-v/vm*(vh-4)}" width="${bw*.68}" height="${v/vm*(vh-4)}" fill="${up(i)?'#2FE39A':'#FF5C7A'}" opacity=".35"/>`}}
  const c=P.cd.c,line=(arr,col)=>{let d='';for(let i=s0;i<e;i++)if(arr[i]!=null)d+=(d?'L':'M')+x(i)+' '+y(arr[i]);return d?`<path d="${d}" fill="none" stroke="${col}" stroke-width="1.3"/>`:''};
  if(P.ind.sma)o+=line(CLAB.SMA(c,P.smaN),'#FFC857');if(P.ind.ema)o+=line(CLAB.EMA(c,P.emaN),'#38E1FF');
  if(P.ind.boll){const b=CLAB.BOLL(c);o+=line(b.up,'#8aa0c4')+line(b.mid,'#5b6b8c')+line(b.lo,'#8aa0c4')}
  if(P.ind.vwap&&['5m','15m','1h'].includes(P.tf))o+=line(CLAB.VWAP(P.cd.h,P.cd.l,c,P.cd.v||[],P.cd.d.map(t=>t.slice(0,10))),'#B388FF');
  if(P.ind.fib&&window.FIB){const fa=FIB.analyse({h:P.cd.h,l:P.cd.l,c},e);if(fa&&fa.ok)o+=FIB.lines(fa,y,pl,R,[g.lo,g.hi])}
  const sub=(top,h,label)=>`<rect x="${pl}" y="${top}" width="${R-pl}" height="${h}" fill="none" stroke="#16223a"/><text x="${pl+3}" y="${top+10}" font-size="9" fill="#8aa0c4">${label}</text>`;
  if(P.ind.rsi){const top=H-bot-rh-mh+2,h=rh-6,ry=v=>top+(100-v)/100*h,r=CLAB.RSI(c);o+=sub(top,h,'RSI 14')+`<line x1="${pl}" x2="${R}" y1="${ry(70)}" y2="${ry(70)}" stroke="#FF5C7A" stroke-dasharray="2 3"/><line x1="${pl}" x2="${R}" y1="${ry(30)}" y2="${ry(30)}" stroke="#2FE39A" stroke-dasharray="2 3"/>`;let d='';for(let i=s0;i<e;i++)if(r[i]!=null)d+=(d?'L':'M')+x(i)+' '+ry(r[i]);o+=`<path d="${d}" fill="none" stroke="#FFC857"/>`}
  if(P.ind.macd){const top=H-bot-mh+2,h=mh-6,m=CLAB.MACD(c),vals=m.hist.slice(s0,e).filter(v=>v!=null),mx=Math.max(1e-9,...vals.map(Math.abs)),my=v=>top+h/2-v/mx*h/2;o+=sub(top,h,'MACD 12,26,9');for(let i=s0;i<e;i++)if(m.hist[i]!=null)o+=`<rect x="${x(i)-bw*.3}" y="${Math.min(my(0),my(m.hist[i]))}" width="${bw*.6}" height="${Math.abs(my(m.hist[i])-my(0))}" fill="${m.hist[i]>=0?'#2FE39A':'#FF5C7A'}" opacity=".7"/>`}
  const lp=cd.c[e-1];o+=`<line x1="${pl}" x2="${R}" y1="${y(lp)}" y2="${y(lp)}" stroke="${up(e-1)?'#2FE39A':'#FF5C7A'}" stroke-dasharray="1 3"/><rect x="${R+1}" y="${y(lp)-7}" width="${pr-3}" height="14" fill="${up(e-1)?'#2FE39A':'#FF5C7A'}"/><text x="${R+4}" y="${y(lp)+3}" font-size="10" fill="#04120C" font-weight="700">${f2(lp)}</text>`;
  const col='#FFC857';P.draw.forEach(d=>{o+=shape(P,g,d,col).o});
  o+=`<g class="ov"></g></svg>`;return o}
const ptFrom=(P,svg,ev)=>{const r=svg.getBoundingClientRect(),g=P.g,px=(ev.clientX-r.left)*g.W/r.width,py=(ev.clientY-r.top)*g.H/r.height,i=g.ix(px);let p=g.inv(py);if(S.magnet){const tol=(g.hi-g.lo)*.015;p=snapPrice(P.cd,i,p,tol)}return{px,py,i,p,t:P.cd.d[i]}};

// ---------------------------------------------------------------- screen
const css=document.createElement('style');css.textContent=`#ws{display:flex;gap:6px;align-items:flex-start}#wsL{display:flex;flex-direction:column;gap:3px;position:sticky;top:6px}#wsL button{width:34px;height:34px;border:1px solid #1B2C48;background:#0B1424;color:#cfe0f5;border-radius:6px;cursor:pointer;font-size:15px}#wsL button.on{background:#1F6A4A;color:#fff}#wsL hr{width:100%;border:0;border-top:1px solid #1B2C48;margin:2px 0}
.wsMv{cursor:grab;color:#8aa0c4;padding:0 4px;font-size:15px;user-select:none}.wsP.over{outline:2px dashed #38E1FF}.wsP.drag{opacity:.5}.wsBg{font-size:11px;padding:2px 6px;border-radius:10px;white-space:nowrap}.wsBg.ok{background:#0e3b2c;color:#2FE39A}.wsBg.warn{background:#3b2f0e;color:#FFC857}.wsBg.bad{background:#3b0e18;color:#FF5C7A}#wsCtb{display:flex;gap:6px;flex-wrap:wrap;align-items:center}#wsM{flex:1;min-width:0}#wsG{display:grid;gap:6px}.wsP{background:#0B1424;border:1px solid #1B2C48;border-radius:8px;overflow:hidden}.wsP.act{border-color:#2FE39A}.wsH{display:flex;flex-wrap:wrap;gap:4px;align-items:center;padding:4px 6px;border-bottom:1px solid #1B2C48}.wsH input,.wsH select{background:#071120;color:#E7F0FF;border:1px solid #1B2C48;border-radius:5px;padding:3px 5px;font-size:12px}.wsH input.sy{width:92px;font-weight:700}
.wsH button{background:transparent;color:#9FB6D0;border:1px solid #1B2C48;border-radius:5px;cursor:pointer;padding:2px 7px}.wsI{position:relative}.wsI>summary{list-style:none;cursor:pointer;border:1px solid #1B2C48;border-radius:5px;padding:2px 8px;font-size:12px;color:#9FB6D0}.wsI>div{position:absolute;z-index:20;background:#0B1424;border:1px solid #1B2C48;border-radius:8px;padding:8px;min-width:190px;box-shadow:0 8px 24px #0008}.wsI label{display:flex;gap:6px;align-items:center;font-size:12px;margin:3px 0}.wsI input[type=number]{width:54px}
#wsR{width:190px;flex:none;background:#0B1424;border:1px solid #1B2C48;border-radius:8px;padding:6px;position:sticky;top:6px}#wsR li{display:flex;justify-content:space-between;cursor:pointer;padding:4px 2px;border-bottom:1px solid #16223a;font-size:12px}#wsR ul{list-style:none;margin:6px 0;padding:0}
#wsT{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:6px}#wsT select,#wsT input{background:#071120;color:#E7F0FF;border:1px solid #1B2C48;border-radius:5px;padding:4px 6px}.wsRd{font-size:11px;color:#9FB6D0;padding:2px 8px;min-height:16px}
#wsT select,#wsT input,.wsH select,.wsH input{width:auto!important;display:inline-block!important;margin:0!important}.wsH input.sy{width:92px!important}.wsI input[type=checkbox],#wsT input[type=checkbox]{width:auto!important;margin:0 4px 0 0!important}.wsI input[type=number]{width:56px!important}#wsT label,.wsI label{display:inline-flex!important;gap:4px;align-items:center;justify-content:flex-start!important;width:auto!important}.wsI label{display:flex!important}#wsR input{width:110px!important}
@media(max-width:820px){#ws{flex-direction:column}#wsL{flex-direction:row;flex-wrap:wrap;position:static}#wsR{width:auto;position:static}#wsG{grid-template-columns:1fr!important}}`;document.head.appendChild(css);
const CT={futures:[],options:{}};
const ctSyms=()=>[...CT.futures.map(f=>f.sym),...Object.values(CT.options).flatMap(o=>o.rows.flatMap(r=>[r.ce,r.pe]))];
const syms=()=>[...ctSyms(),...((typeof API!=='undefined'&&API.candles_index&&API.candles_index.symbols)||['NIFTY','BANKNIFTY'])];
const WLget=()=>{try{const v=store.get('watchlist',['NIFTY','BANKNIFTY','RELIANCE','HDFCBANK','INFY','TCS']);return Array.isArray(v)?v:JSON.parse(v)}catch(e){return['NIFTY','BANKNIFTY']}};
const _svgOf=svgOf;
svgOf=function(P){let s=_svgOf(P);if(!P.g||!P.cd||!isIntra(P.tf))return s;const g=P.g,cd=P.cd;let add='';
  const TS=P.cd.ts,idx=ts=>{if(!TS)return -1;let lo=0,hi=TS.length-1,r=-1;while(lo<=hi){const m=(lo+hi)>>1;if(TS[m]<=ts){r=m;lo=m+1}else hi=m-1}return r};
  (P.ln||[]).forEach(l=>{if(l.price==null||l.price<g.lo||l.price>g.hi)return;const col=l.kind==='SL'?'#FF5C7A':l.kind==='TARGET'?'#2FE39A':'#FFC857',yy=g.y(l.price);add+=`<line x1="${g.pl}" x2="${g.W-g.pr}" y1="${yy}" y2="${yy}" stroke="${col}" stroke-dasharray="6 3" opacity=".9"/><text x="${g.pl+4}" y="${yy-3}" font-size="9" fill="${col}">${E(l.kind||'')} ${f2(l.price)}</text>`});
  (P.mk||[]).forEach(m=>{if(m.price==null)return;const i=idx(m.ts);if(i<g.s0||i>=g.e)return;const xx=g.x(i),yy=g.y(m.price),buy=/BUY/.test(m.type),col=buy?'#2FE39A':/SL/.test(m.type)?'#FF5C7A':/TARGET/.test(m.type)?'#2FE39A':'#FFC857';
    add+=buy?`<path d="M${xx} ${yy+2}L${xx-6} ${yy+13}L${xx+6} ${yy+13}Z" fill="${col}"/>`:`<path d="M${xx} ${yy-2}L${xx-6} ${yy-13}L${xx+6} ${yy-13}Z" fill="${col}"/>`;add+=`<text x="${xx+8}" y="${buy?yy+12:yy-6}" font-size="9" fill="${col}">${E(m.text||m.type)} ${f2(m.price)}</text>`});
  const n=cd.c.length,lc=cd.c[n-1];if(lc!=null&&lc>=g.lo&&lc<=g.hi){const yy=g.y(lc),up=cd.c[n-1]>=cd.o[n-1],col=up?'#2FE39A':'#FF5C7A';add+=`<line x1="${g.pl}" x2="${g.W-g.pr}" y1="${yy}" y2="${yy}" stroke="${col}" stroke-dasharray="1 3"/><rect x="${g.W-g.pr+1}" y="${yy-7}" width="${g.pr-3}" height="14" fill="${col}"/><text x="${g.W-g.pr+4}" y="${yy+3}" font-size="10" fill="#04120C">${f2(lc)}</text>`}
  return s.replace(/<\/svg>\s*$/,add+'</svg>')};

function cols(){const n=S.max?1:S.panes.length;return S.cols>0?Math.min(S.cols,Math.max(1,n)):(n<=1?1:n<=2?2:n<=4?2:3)}
function paneHtml(P,k){const h=E(P.id);return `<div class="wsP ${k===S.active?'act':''}" data-id="${h}" style="${P.wide?'grid-column:span 2':''}"><div class="wsH"><span class="wsMv" draggable="true" data-mv="${h}" title="Drag this handle to move the chart to another place">⠿</span>
 <input class="sy" list="wsSyms" value="${E(P.sym)}" data-f="sym" title="Type a symbol, press Enter">
 <select data-f="tf">${TFS.map(([v,t])=>`<option value="${v}" ${v===P.tf?'selected':''}>${t}</option>`).join('')}</select>
 <select data-f="type">${TYPES.map(([v,t])=>`<option value="${v}" ${v===P.type?'selected':''}>${t}</option>`).join('')}</select>
 <details class="wsI"><summary>Indicators</summary><div>${IND.map(([v,t])=>`<label><input type="checkbox" data-ind="${v}" ${P.ind[v]?'checked':''}> ${t}${v==='sma'?` <input type="number" data-f="smaN" min="2" max="400" value="${P.smaN}">`:v==='ema'?` <input type="number" data-f="emaN" min="2" max="400" value="${P.emaN}">`:''}</label>`).join('')}</div></details>
 <span class="wsBd" id="bd_${h}">${badge(P)}</span><span style="flex:1"></span><button data-a="wide" title="Wider / normal width">↔</button><button data-a="tall" title="Change height">↕</button><button data-a="max" title="Maximise / restore">⛶</button><button data-a="dup" title="Copy this chart">⧉</button><button data-a="close" title="Close chart">✕</button></div>
 <div class="wsB">${P.err?`<div class="danger" style="margin:8px"><b>DATA UNAVAILABLE.</b> ${E(P.err)}</div>`:P.cd?svgOf(P):'<p class="mut" style="padding:12px">Loading…</p>'}</div><div class="wsRd" id="rd_${h}"></div></div>`}
function paint(){const el=$('#s-charts');if(!el)return;restore();
  const list=S.max?S.panes.filter(p=>p.id===S.max):S.panes;const n=list.length;S.panes.forEach(p=>{p.h=p.hz||(n<=2?430:n<=4?340:300)});
  const wl=WLget();
  el.innerHTML=`<h1>Charts <small class="mut">${S.panes.length} chart${S.panes.length===1?'':'s'} · no limit</small></h1>
  <div id="wsT"><button class="btn sm" id="wsAdd">＋ Add chart</button><span id="wsCtb">${ctHtml()}</span><label>Columns <select id="wsCols">${[0,1,2,3,4,5,6].map(v=>`<option value="${v}" ${v===S.cols?'selected':''}>${v?v:'Auto'}</option>`).join('')}</select></label>
   <label><input type="checkbox" id="wsSync" ${S.syncTf?'checked':''}> Same timeframe for all</label><label><input type="checkbox" id="wsMag" ${S.magnet?'checked':''}> Magnet</label>
   <span style="flex:1"></span><select id="wsLay"><option value="">Saved layouts…</option>${Object.keys(S.lay).map(k=>`<option>${E(k)}</option>`).join('')}</select><button class="btn sm grey" id="wsSave">Save layout</button><button class="btn sm grey" id="wsDel">Delete layout</button><button class="btn sm grey" id="wsSvg">Download chart (SVG)</button><button class="btn sm grey" id="wsWl">${S.wl?'Hide':'Show'} watchlist</button></div>
  <div id="ws"><div id="wsL">${TOOLS.map(([k,i,t])=>`<button data-tool="${k}" class="${S.tool===k?'on':''}" title="${E(t)}">${i}</button>`).join('')}<hr><button data-a="stay" class="${S.stay?'on':''}" title="Stay in drawing mode">⏩</button><button data-a="lock" class="${S.lock?'on':''}" title="Lock drawings (no drawing or erasing)">🔒</button><button data-a="undo" title="Undo last drawing">↶</button><button data-a="clr" title="Clear drawings on this chart">🗑</button></div>
  <div id="wsM"><div id="wsG" style="grid-template-columns:repeat(${cols()},minmax(0,1fr))">${list.map(p=>paneHtml(p,S.panes.indexOf(p))).join('')}</div><datalist id="wsSyms">${syms().slice(0,600).map(s=>`<option value="${E(s)}">`).join('')}</datalist>
  <p class="help">Wheel = zoom · drag = move · pick a tool on the left, then click on the chart. Buy/sell, orders and replay practice live in <b>Replay &amp; Practice</b>. Drawings are saved in this browser per chart.</p></div>
  ${S.wl?`<div id="wsR"><b>Watchlist</b><ul>${wl.map(s=>{let q=null;try{q=Q(s)}catch(e){}return `<li data-s="${E(s)}"><span>${E(s)}</span><span>${q&&q.p!=null?f2(q.p):'—'} <a href="#" data-rm="${E(s)}" title="remove">✕</a></span></li>`}).join('')||'<li>empty</li>'}</ul><div><input id="wsWi" placeholder="symbol" style="width:110px;background:#071120;color:#fff;border:1px solid #1B2C48;border-radius:5px;padding:3px"> <button class="btn sm" id="wsWa">Add</button></div><p class="help">Click a symbol to show it in the highlighted chart.</p></div>`:''}</div>`;
  wire(el)}
function ctHtml(){const o=CT.options,u=Object.keys(o);if(!CT.futures.length&&!u.length)return '<span class="mut" title="Futures and option contracts are streamed by the laptop runner after the Shoonya login">Futures/Options: runner offline</span>';
  const og=u.map(k=>`<optgroup label="${E(k)} options · expiry ${E(o[k].expiry)} · ATM ${E(o[k].atm)}">${o[k].rows.map(r=>`<option value="${E(r.ce)}">${E(k)} ${r.strike} CE · ${r.ce_ltp==null?'—':f2(r.ce_ltp)}</option><option value="${E(r.pe)}">${E(k)} ${r.strike} PE · ${r.pe_ltp==null?'—':f2(r.pe_ltp)}</option>`).join('')}</optgroup>`).join('');
  return `<select id="wsCt"><option value="">Futures &amp; Options…</option>${CT.futures.length?`<optgroup label="Futures">${CT.futures.map(f=>`<option value="${E(f.sym)}">${E(f.sym)} · ${f.ltp==null?'—':f2(f.ltp)}</option>`).join('')}</optgroup>`:''}${og}</select>${u.map(k=>`<button class="btn sm grey" data-atm="${E(k)}" title="Open the ${E(k)} index, its ATM Call and its ATM Put side by side">＋ ${E(k)} spot + ATM CE + PE</button>`).join('')}`}
async function loadContracts(){try{const L=(typeof hubFresh==='function'&&hubFresh(15000))||await Promise.race([laptopState(),new Promise(r=>setTimeout(()=>r(null),2500))]);const c=L&&L.contracts;if(c){CT.futures=(c.futures||[]);CT.options=c.options||{}}}catch(e){}}
function wireCt(el){const sel=$('#wsCt',el);if(sel)sel.onchange=async()=>{const v=sel.value;if(!v)return;const P=S.panes[S.active]||S.panes[0];P.sym=v;if(!isIntra(P.tf))P.tf='5m';P.draw=[];await reload(P);paint()};
  $$('[data-atm]',el).forEach(b=>b.onclick=async()=>{const u=b.dataset.atm,o=CT.options[u];if(!o)return;const row=o.rows.find(r=>r.strike===o.atm)||o.rows[Math.floor(o.rows.length/2)],P0=S.panes[S.active]||S.panes[0],tf=isIntra(P0.tf)?P0.tf:'5m';
    [u,row.ce,row.pe].forEach(sym=>S.panes.push(newPane({sym,tf})));S.active=S.panes.length-1;S.cols=S.cols||3;save();paint()})}
const getP=id=>S.panes.find(p=>p.id===id);
function repaintPane(P){const w=$('#s-charts')&&$('#s-charts').querySelector(`.wsP[data-id="${P.id}"] .wsB`);if(!w)return;w.innerHTML=P.err?`<div class="danger" style="margin:8px"><b>DATA UNAVAILABLE.</b> ${E(P.err)}</div>`:P.cd?svgOf(P):'<p class="mut" style="padding:12px">Loading…</p>';updBadge(P);bindSvg(P)}
async function reload(P){P.ha=null;repaintPane(P);await loadPane(P);P.to=null;repaintPane(P);save()}
function bindSvg(P){const el=$('#s-charts');const w=el&&el.querySelector(`.wsP[data-id="${P.id}"] .wsB`);if(!w||!P.g||w._b)return;w._b=1;
  const rd=el.querySelector('#rd_'+P.id),cur=()=>w.querySelector('svg'),setOv=h=>{const s=cur(),o=s&&s.querySelector('.ov');if(o)o.innerHTML=h};let drag=null;
  const overlay=(pt)=>{const g=P.g;let o=`<line x1="${pt.px}" x2="${pt.px}" y1="0" y2="${g.H-g.bot}" stroke="#5b6b8c" stroke-dasharray="2 3"/><line x1="${g.pl}" x2="${g.W-g.pr}" y1="${pt.py}" y2="${pt.py}" stroke="#5b6b8c" stroke-dasharray="2 3"/><rect x="${g.W-g.pr+1}" y="${pt.py-7}" width="${g.pr-3}" height="14" fill="#38E1FF"/><text x="${g.W-g.pr+4}" y="${pt.py+3}" font-size="10" fill="#04120C">${f2(g.inv(pt.py))}</text>`;
    if(P.pend&&P.pend.length&&NEED[S.tool]&&S.tool!=='x'){const tmp={t:S.tool,pts:[...P.pend,...Array(NEED[S.tool]-P.pend.length).fill({t:pt.t,p:pt.p})],txt:''};o+=shape(P,g,tmp,'#FFC857').o}return o};
  w.addEventListener('pointermove',ev=>{const svg=cur();if(!svg||!P.cd)return;const pt=ptFrom(P,svg,ev),cd=P.cd,i=pt.i;
    if(drag){const to=Math.max(P.g.nv,Math.min(P.g.n,drag.to+Math.round((drag.px-pt.px)/P.g.bw)));const nt=to>=P.g.n?null:to;if(nt!==P.to){P.to=nt;repaintPane(P)}return}
    setOv(overlay(pt));if(rd){const pc=i>0?(cd.c[i]-cd.c[i-1])/cd.c[i-1]*100:0;rd.innerHTML=`${E(cd.d[i].slice(0,16).replace('T',' '))} · O ${f2(cd.o[i])} H ${f2(cd.h[i])} L ${f2(cd.l[i])} C ${f2(cd.c[i])} · <span style="color:${pc>=0?'#2FE39A':'#FF5C7A'}">${pc>=0?'+':''}${f2(pc)}%</span>${cd.v&&cd.v[i]?' · Vol '+Number(cd.v[i]).toLocaleString('en-IN'):''}`}});
  w.addEventListener('pointerleave',()=>{setOv('');if(drag){drag=null;save()}});
  w.addEventListener('pointerdown',ev=>{S.active=S.panes.indexOf(P);$$('.wsP',el).forEach(x=>x.classList.toggle('act',x.dataset.id===P.id));const svg=cur();if(S.tool!=='cur'||!svg)return;const pt=ptFrom(P,svg,ev);drag={px:pt.px,to:P.to==null?P.g.n:P.to};try{w.setPointerCapture(ev.pointerId)}catch(e){}});
  w.addEventListener('pointerup',()=>{if(drag){drag=null;save()}});
  w.addEventListener('wheel',ev=>{ev.preventDefault();const z=zoomRange(P.g.n,P.g.nv,P.to,ev.deltaY>0?1:-1);P.n=z.nv;P.to=z.to;repaintPane(P);save()},{passive:false});
  w.addEventListener('click',ev=>{const svg=cur();if(!svg||S.tool==='cur'||S.lock)return;const pt=ptFrom(P,svg,ev);
    if(S.tool==='er'){let best=null,bd=9;P.draw.forEach((d,k)=>{shape(P,P.g,d,'').segs.forEach(sg=>{const dd=distSeg(pt.px,pt.py,sg[0],sg[1],sg[2],sg[3]);if(dd<bd){bd=dd;best=k}})});if(best!=null){P.draw.splice(best,1);repaintPane(P);save()}return}
    const need=NEED[S.tool];if(!need)return;P.pend=P.pend||[];P.pend.push({t:pt.t,p:pt.p});
    if(P.pend.length>=need){const d={t:S.tool,pts:P.pend,txt:''};if(S.tool==='x'){const t=prompt('Note text');if(!t){P.pend=null;return}d.txt=t.slice(0,60)}P.draw.push(d);P.pend=null;if(!S.stay){S.tool='cur';$$('#wsL [data-tool]',el).forEach(b=>b.classList.toggle('on',b.dataset.tool==='cur'))}repaintPane(P);save()}
    else setOv(overlay(pt))})}
function wire(el){
  S.panes.forEach(P=>{if(P.cd)bindSvg(P);else if(!P.err&&!P.loading){P.loading=true;loadPane(P).then(()=>{P.loading=false;repaintPane(P)})}});
  $$('#wsL [data-tool]',el).forEach(b=>b.onclick=()=>{S.tool=b.dataset.tool;S.panes.forEach(p=>p.pend=null);$$('#wsL [data-tool]',el).forEach(x=>x.classList.toggle('on',x===b))});
  $$('#wsL [data-a]',el).forEach(b=>b.onclick=()=>{const a=b.dataset.a,P=S.panes[S.active]||S.panes[0];if(a==='stay'){S.stay=!S.stay;b.classList.toggle('on',S.stay)}else if(a==='lock'){S.lock=!S.lock;b.classList.toggle('on',S.lock);save()}else if(a==='undo'&&P){P.draw.pop();repaintPane(P);save()}else if(a==='clr'&&P){P.draw=[];repaintPane(P);save()}});
  $$('.wsP',el).forEach(box=>{const P=getP(box.dataset.id);box.addEventListener('mousedown',()=>{S.active=S.panes.indexOf(P);$$('.wsP',el).forEach(x=>x.classList.toggle('act',x===box))});
    $$('[data-f]',box).forEach(inp=>inp.onchange=async()=>{const f=inp.dataset.f;if(f==='sym'){P.sym=inp.value.trim().toUpperCase()||'NIFTY';P.draw=P.draw.filter(()=>true);await reload(P)}
      else if(f==='tf'){P.tf=inp.value;if(S.syncTf)S.panes.forEach(q=>{q.tf=P.tf});if(S.syncTf){paint()}else await reload(P)}
      else if(f==='type'){P.type=inp.value;repaintPane(P);save()}else{P[f]=Math.max(2,+inp.value||20);repaintPane(P);save()}});
    $$('[data-ind]',box).forEach(c=>c.onchange=()=>{P.ind[c.dataset.ind]=c.checked;repaintPane(P);save();});
    $$('[data-a]',box).forEach(b=>b.onclick=()=>{const a=b.dataset.a;if(a==='close'){if(S.panes.length>1){S.panes.splice(S.panes.indexOf(P),1);S.active=0;S.max=null;save();paint()}}else if(a==='dup'){S.panes.splice(S.panes.indexOf(P)+1,0,newPane({sym:P.sym,tf:P.tf,type:P.type,ind:{...P.ind},cd:P.cd,draw:[]}));save();paint()}else if(a==='wide'){P.wide=!P.wide;save();paint()}else if(a==='tall'){const o=[null,260,430,620,820],k=o.indexOf(P.hz);P.hz=o[(k+1)%o.length];save();paint()}else if(a==='max'){S.max=S.max?null:P.id;paint()}})});
  wireCt(el);
  $$('.wsMv',el).forEach(h=>{h.addEventListener('dragstart',ev=>{ev.dataTransfer.setData('text/plain',h.dataset.mv);ev.dataTransfer.effectAllowed='move';h.closest('.wsP').classList.add('drag')});h.addEventListener('dragend',()=>$$('.wsP',el).forEach(x=>x.classList.remove('drag','over')))});
  $$('.wsP',el).forEach(b=>{b.addEventListener('dragover',ev=>{ev.preventDefault();b.classList.add('over')});b.addEventListener('dragleave',()=>b.classList.remove('over'));
    b.addEventListener('drop',ev=>{ev.preventDefault();const a=getP(ev.dataTransfer.getData('text/plain')),t=getP(b.dataset.id);if(!a||!t||a===t)return;const ia=S.panes.indexOf(a),it=S.panes.indexOf(t);S.panes.splice(ia,1);const jt=S.panes.indexOf(t);S.panes.splice(ia<it?jt+1:jt,0,a);save();paint()})});
  $('#wsAdd',el).onclick=()=>{const P=S.panes[S.active]||S.panes[0];S.panes.push(newPane({sym:P?P.sym:'NIFTY',tf:P?P.tf:'1d',cd:P?P.cd:null}));S.active=S.panes.length-1;save();paint()};
  $('#wsCols',el).onchange=e=>{S.cols=+e.target.value;save();paint()};$('#wsSync',el).onchange=e=>{S.syncTf=e.target.checked;save()};$('#wsMag',el).onchange=e=>{S.magnet=e.target.checked;save()};
  $('#wsSave',el).onclick=()=>{const n=prompt('Name for this layout');if(!n)return;S.lay[n]=JSON.parse(JSON.stringify(ser()));store.set('ws_layouts',JSON.stringify(S.lay));paint()};
  $('#wsLay',el).onchange=e=>{const l=S.lay[e.target.value];if(!l)return;S.panes=l.panes.map(p=>newPane(p));S.cols=l.cols||0;S.active=0;S.max=null;save();paint()};
  $('#wsDel',el).onclick=()=>{const k=$('#wsLay',el).value;if(!k)return;delete S.lay[k];store.set('ws_layouts',JSON.stringify(S.lay));paint()};
  $('#wsSvg',el).onclick=()=>{const P=S.panes[S.active]||S.panes[0];if(!P||!P.cd)return;const s=svgOf(P).replace('<svg ','<svg xmlns="http://www.w3.org/2000/svg" ');const a=document.createElement('a');a.href='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(s);a.download=P.sym+'-'+P.tf+'.svg';a.click()};
  $('#wsWl',el).onclick=()=>{S.wl=!S.wl;paint()};
  const wa=$('#wsWa',el);if(wa)wa.onclick=()=>{const v=$('#wsWi',el).value.trim().toUpperCase();if(!v)return;const l=WLget();if(!l.includes(v))l.push(v);store.set('watchlist',l);paint()};
  $$('#wsR li',el).forEach(li=>li.onclick=async ev=>{const rm=ev.target.closest('[data-rm]');if(rm){ev.preventDefault();store.set('watchlist',WLget().filter(s=>s!==rm.dataset.rm));paint();return}const P=S.panes[S.active]||S.panes[0];P.sym=li.dataset.s;await reload(P);paint()})}
let liveT=null,liveN=0;
async function liveTick(){if((location.hash||'').slice(1)!=='charts'||!$('#s-charts'))return;liveN++;
  if(liveN%5===0){const before=JSON.stringify(CT);await loadContracts();if(JSON.stringify(CT)!==before){const b=$('#wsCtb');if(b&&!(document.activeElement&&document.activeElement.id==='wsCt')){b.innerHTML=ctHtml();wireCt($('#s-charts'))}}}
  const ps=S.panes.filter(p=>isIntra(p.tf));
  await Promise.all(ps.map(async p=>{if(p.pend&&p.pend.length)return;
    if(!p.cd){if(!p.loading&&liveN%3===0){p.loading=true;await loadPane(p);p.loading=false;repaintPane(p)}return}
    const j=await runnerMin(p.sym);if(!j){if(p.src!=='lost'){p.src='lost';updBadge(p)}return}
    const old=p.cd,nc=aggMin(j.candles,tfMin(p.tf)),n=nc.d.length,lo=old.d.length;
    const ch=n!==lo||nc.c[n-1]!==old.c[lo-1]||nc.h[n-1]!==old.h[lo-1]||nc.l[n-1]!==old.l[lo-1]||nc.v[n-1]!==old.v[lo-1]||(j.markers||[]).length!==(p.mk||[]).length;
    p.cd=nc;p.ha=null;p.mk=j.markers||[];p.ln=j.lines||[];p.src='live';p.tick=j.last_tick;p.at=Date.now();if(ch)repaintPane(p);else updBadge(p)}))}
R.charts=async function(){restore();await loadContracts();paint();clearInterval(liveT);liveT=setInterval(liveTick,2000)};
// open a symbol from anywhere (tables have "chart" buttons that call openChart)
window.WS={open:function(sym){restore();const P=S.panes[S.active]||S.panes[0];if(P&&sym){P.sym=String(sym).toUpperCase();P.cd=null;P.err='';P.ha=null;P.loading=false}}};
try{window.openChart=openChart=function(id){WS.open(id);show('charts')}}catch(e){window.openChart=function(id){WS.open(id);show('charts')}}
})();
