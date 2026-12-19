global.window={};require('../docs/chartlab.js');const L=window.CLAB,r=[];const ok=(n,c)=>r.push([n,!!c]);const near=(a,b,e=1e-3)=>Math.abs(a-b)<e;
ok('sma5',near(L.SMA([1,2,3,4,5,6],5)[5],4)&&L.SMA([1,2,3,4,5,6],5)[3]===null);
ok('ema',near(L.EMA([1,2,3,4,5,6],3)[2],2)&&near(L.EMA([1,2,3,4,5,6],3)[3],3));
const rs=L.RSI([44.34,44.09,44.15,43.61,44.33,44.83,45.10,45.42,45.84,46.08,45.89,46.03,45.61,46.28,46.28],14);ok('rsi',near(rs[14],70.46,0.1));
// 1-minute -> 5-minute
const d=[],o=[],h=[],l=[],c=[],v=[];for(let i=0;i<30;i++){const m=15+i;d.push(`2026-12-17T09:${String(m).padStart(2,'0')}:00+05:30`.replace(/T09:(\d\d)/,(x,mm)=>{const t=555+i;return 'T'+String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0')}));o.push(100+i);h.push(101+i);l.push(99+i);c.push(100.5+i);v.push(10)}
const R=L.resample({d,o,h,l,c,v},'5m');ok('5m count',R.d.length===6);ok('5m ohlcv',R.o[0]===100&&R.h[0]===105&&R.l[0]===99&&R.c[0]===104.5&&R.v[0]===50);
const R2=L.resample({d,o,h,l,c,v},'15m');ok('15m',R2.d.length===2&&R2.v[0]===150);
const w=L.resample({d:['2026-12-14','2026-12-15','2026-12-18','2026-12-21'],o:[1,2,3,4],h:[2,3,4,5],l:[0,1,2,3],c:[1,2,3,4],v:[1,1,1,1]},'1w');ok('weekly',w.d.length===2&&w.v[0]===3);
const mo=L.resample({d:['2026-11-30','2026-12-01','2026-12-02'],o:[1,2,3],h:[1,2,3],l:[1,2,3],c:[1,2,3],v:[1,1,1]},'1mo');ok('monthly',mo.d.length===2);
// Black-Scholes reference: S=100 K=100 t=1 r=5% sigma=20% call 10.4506, delta .6368, gamma .01876, vega .3752 per 1%
const g=L.bs(100,100,1,.05,.2,'C');ok('bs price',near(g.price,10.4506,0.01));ok('bs delta',near(g.delta,0.6368,0.001));ok('bs gamma',near(g.gamma,0.018762,0.0002));ok('bs vega',near(g.vega,0.3752,0.003));
const p=L.bs(100,100,1,.05,.2,'P');ok('put-call parity',near(g.price-p.price,100-100*Math.exp(-.05),0.01));
ok('iv roundtrip',near(L.iv(g.price,100,100,1,.05,'C'),0.2,0.001));
// payoff: long straddle at 100 paying 10 total -> BE 90 and 110
const legs=[{type:'C',side:1,K:100,prem:5,qty:1},{type:'P',side:1,K:100,prem:5,qty:1}];ok('payoff',L.payoff(legs,100)===-10&&L.payoff(legs,120)===10);
const be=L.breakevens(legs,80,120);ok('breakevens',be.length===2&&near(be[0],90,0.1)&&near(be[1],110,0.1));
const pr=L.pressure(100,110,100,110,1000);ok('pressure close at high',pr.buy===1000&&pr.sell===0);const pr2=L.pressure(100,110,100,105,1000);ok('pressure mid',near(pr2.buy,500));
ok('alert up',L.checkAlert({kind:'cross_above',x:10},[9,11],[],1)&&!L.checkAlert({kind:'cross_above',x:10},[11,12],[],1));
ok('alert rsi',L.checkAlert({kind:'rsi_below',x:30},[],[40,25],1));
const st=L.stats([{pnl:100},{pnl:-50},{pnl:-70},{pnl:30}]);ok('stats',st.trades===4&&st.wins===2&&st.win_rate===50&&st.net===10&&st.max_drawdown===-120);
ok('csv',L.csv([['a','b,c'],[1,'x"y']])==='a,"b,c"\n1,"x""y"');
const m=L.MACD(Array.from({length:60},(_,i)=>100+i));ok('macd',m.macd[59]>0);
console.log(JSON.stringify(r));
