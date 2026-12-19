global.window={};require('../docs/fib.js');
// rise 100->200 over 30 bars with small noise, then pullback to ~138 (61.8% retrace = 138.2)
const h=[],l=[],c=[];for(let i=0;i<=30;i++){const p=100+i*100/30;c.push(p);h.push(p+1);l.push(p-1)}
for(let i=1;i<=20;i++){const p=200-i*62/20;c.push(p);h.push(p+1);l.push(p-1)}
for(let i=0;i<4;i++){c.push(138+i*.5);h.push(139+i*.5);l.push(137+i*.5)}
const a=window.FIB.analyse({h,l,c});
const out={ok:a.ok,up:a.up,hi:a.hi,lo:a.lo,r618:a.ret.find(x=>x.r===0.618).p,e1272:a.ext.find(x=>x.r===1.272).p,t0:a.targets[0].p,i1:a.i1};
console.log(JSON.stringify(out));
// look-ahead check: newest K candles can never be pivots
const b=window.FIB.analyse({h:h.slice(0,52),l:l.slice(0,52),c:c.slice(0,52)});console.log(JSON.stringify({i1:b.i1,lastIdx:51,K:b.K}));
