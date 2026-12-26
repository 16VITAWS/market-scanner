/* AUTO FIBONACCI + SUPPORT/RESISTANCE. Pure maths on the candles you are looking at; only candles up to the last one shown are used.
   Pivots need K candles on each side, so the newest K candles never make a pivot (no look-ahead). These are reference levels, not predictions. */
(function(){
'use strict';
const RET=[0.236,0.382,0.5,0.618,0.786],EXT=[1.272,1.618,2.0];
function atr(h,l,c,n=14){const t=[];for(let i=1;i<h.length;i++)t.push(Math.max(h[i]-l[i],Math.abs(h[i]-c[i-1]),Math.abs(l[i]-c[i-1])));const s=t.slice(-n);return s.length?s.reduce((a,b)=>a+b,0)/s.length:0}
function pivots(h,l,K){const P=[];for(let i=0;i<h.length-K;i++){let hi=true,lo=true;for(let j=1;j<=K;j++){if(i-j>=0&&(h[i]<=h[i-j]))hi=false;if(h[i]<=h[i+j])hi=false;if(i-j>=0&&(l[i]>=l[i-j]))lo=false;if(l[i]>=l[i+j])lo=false}
  if(hi)P.push({i,p:h[i],t:'H'});if(lo)P.push({i,p:l[i],t:'L'})}return P.sort((a,b)=>a.i-b.i)}
// alternate H/L, keep only swings bigger than minMove
function swings(P,minMove){const S=[];for(const q of P){const last=S[S.length-1];if(!last){S.push({...q});continue}
  if(q.t===last.t){if((q.t==='H'&&q.p>last.p)||(q.t==='L'&&q.p<last.p))S[S.length-1]={...q};continue}
  if(Math.abs(q.p-last.p)>=minMove)S.push({...q});}
 return S}
function analyse(cd,upto){
 const n=Math.min(upto==null?cd.c.length:upto,cd.c.length);if(n<12)return {ok:false,why:'need at least 12 candles'};
 const h=cd.h.slice(0,n),l=cd.l.slice(0,n),c=cd.c.slice(0,n),K=n>=60?3:2,A=atr(h,l,c),last=c[n-1];
 const minMove=Math.max(A*2,last*0.004);
 const P=pivots(h,l,K),S=swings(P,minMove);
 if(S.length<2)return {ok:false,why:'no completed swing yet (price has not made a swing bigger than '+minMove.toFixed(2)+')'};
 const a=S[S.length-2],b=S[S.length-1],up=b.t==='H',hi=up?b.p:a.p,lo=up?a.p:b.p,rg=hi-lo;
 // retracement levels measured back from the swing end; extension targets continue in the leg's direction
 const ret=RET.map(r=>({r,p:up?hi-r*rg:lo+r*rg,kind:'ret'}));
 const ext=EXT.map(e=>({r:e,p:up?lo+e*rg:hi-e*rg,kind:'ext'}));
 // support / resistance = clusters of pivot prices (within 0.35 ATR), strength = number of touches
 const tol=Math.max(A*0.35,last*0.0008),cl=[];
 for(const q of P){const m=cl.find(x=>Math.abs(x.p-q.p)<=tol);if(m){m.p=(m.p*m.n+q.p)/(m.n+1);m.n++}else cl.push({p:q.p,n:1})}
 const sr=cl.filter(x=>x.n>=2||Math.abs(x.p-last)<A*6).map(x=>({p:x.p,n:x.n,type:x.p>last?'RESISTANCE':'SUPPORT'}));
 // confluence: a fib level sitting on a support/resistance cluster
 const lv=[...ret,...ext].map(f=>{const s=sr.find(x=>Math.abs(x.p-f.p)<=tol);return {...f,conf:s?s.n:0}});
 const above=lv.filter(x=>x.p>last).sort((x,y)=>x.p-y.p),below=lv.filter(x=>x.p<last).sort((x,y)=>y.p-x.p);
 // how far through the leg is price (0 = at swing end, 1 = fully retraced)
 const depth=up?(hi-last)/rg:(last-lo)/rg;
 let bias,tg,inv;
 if(up){bias=depth<=1?'Last swing is UP (from '+lo.toFixed(2)+' to '+hi.toFixed(2)+'); price has retraced '+(depth*100).toFixed(0)+'% of it.':'Price fell below the swing start - the up-swing is broken.';
  tg=[{p:hi,name:'swing high (100%)'},...ext.map(x=>({p:x.p,name:'ext '+x.r}))].filter(x=>x.p>last);inv=below.find(x=>x.kind==='ret')||{p:lo}}
 else{bias=depth<=1?'Last swing is DOWN (from '+hi.toFixed(2)+' to '+lo.toFixed(2)+'); price has retraced '+(depth*100).toFixed(0)+'% of it.':'Price rose above the swing start - the down-swing is broken.';
  tg=[{p:lo,name:'swing low (100%)'},...ext.map(x=>({p:x.p,name:'ext '+x.r}))].filter(x=>x.p<last);inv=above.find(x=>x.kind==='ret')||{p:hi}}
 return {ok:true,up,hi,lo,rg,i0:a.i,i1:b.i,ret,ext,sr,lv,above,below,depth,bias,targets:tg,stop:inv.p,last,atr:A,tol,K,minMove}}
function lines(a,y,x0,x1,range){ // SVG fragment
 if(!a||!a.ok)return '';const [lo,hi]=range;let o='';
 const col={ret:'#F4A261',ext:'#B388FF'};
 for(const f of a.lv){if(f.p<lo||f.p>hi)continue;const yy=y(f.p);o+=`<line x1="${x0}" x2="${x1}" y1="${yy}" y2="${yy}" stroke="${col[f.kind]}" stroke-dasharray="${f.conf?'':'3 3'}" stroke-width="${f.conf?1.6:.8}" opacity=".85"/><text x="${x1-4}" y="${yy-2}" text-anchor="end" font-size="9" fill="${col[f.kind]}">${f.kind==='ret'?(f.r*100).toFixed(1)+'%':'ext '+f.r}${f.conf?' ★':''} ${f.p.toFixed(2)}</text>`}
 for(const s of a.sr){if(s.p<lo||s.p>hi)continue;const yy=y(s.p);o+=`<line x1="${x0}" x2="${x1}" y1="${yy}" y2="${yy}" stroke="${s.type==='SUPPORT'?'#2FE39A':'#FF5C7A'}" stroke-width="${Math.min(3,1+s.n*.5)}" opacity=".35"/><text x="${x0+2}" y="${yy-2}" font-size="9" fill="${s.type==='SUPPORT'?'#2FE39A':'#FF5C7A'}">${s.type==='SUPPORT'?'S':'R'}×${s.n}</text>`}
 return o}
function table(a){if(!a)return '';if(!a.ok)return `<p class="mut"><b>Fibonacci:</b> ${a.why}. Nothing is drawn.</p>`;const f=x=>Number(x).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
 const t=a.targets.slice(0,3),risk=Math.abs(a.last-a.stop);
 return `<div class="hl-box"><b>Auto Fibonacci</b> - ${a.bias}<br>
 Levels from the swing ${f(a.lo)} ↔ ${f(a.hi)}: ${a.ret.map(x=>(x.r*100).toFixed(1)+'% = '+f(x.p)).join(' · ')}<br>
 Extensions (${a.up?'up':'down'}): ${a.ext.map(x=>x.r+' = '+f(x.p)).join(' · ')}<br>
 ★ = Fibonacci level sitting on a support/resistance cluster (strongest reference). Nearest above: ${a.above.slice(0,2).map(x=>f(x.p)+(x.conf?'★':'')).join(', ')||'—'}; nearest below: ${a.below.slice(0,2).map(x=>f(x.p)+(x.conf?'★':'')).join(', ')||'—'}.<br>
 ${a.depth<=1?`Reference plan if the ${a.up?'up':'down'}-swing resumes: targets ${t.map(x=>f(x.p)+' ('+x.name+', '+(risk>0?(Math.abs(x.p-a.last)/risk).toFixed(1)+'R':'')+')').join(' → ')||'—'}; invalidation ${f(a.stop)} (risk ${f(risk)}).`:'Swing broken - no continuation targets are shown.'}<br>
 <small class="mut">Pivots need ${a.K} candles each side, so the latest ${a.K} candles never create a pivot. These are price reference levels from past swings, not a forecast; price may ignore them.</small></div>`}
window.FIB={analyse,lines,table,pivots,swings,atr};
})();
