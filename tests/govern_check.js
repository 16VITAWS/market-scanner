// Node harness: loads docs/govern.js maths only (no SECTIONS) and checks it.
global.localStorage=(()=>{let m={};return{getItem:k=>k in m?m[k]:null,setItem:(k,v)=>{m[k]=String(v)},removeItem:k=>{delete m[k]}}})();
global.window=global;require('../docs/govern.js');
const out={};const G=window.GOV;
G.log('a','1');G.log('b','2');G.log('c','3');out.intact=G.verify().ok;
const a=G.readLog();a[1].d='tampered';out.tamper=G.verify(a).ok;
const a2=G.readLog();a2.splice(1,1);out.deleted=G.verify(a2).ok;
out.fresh=[G.freshLabel('live',2),G.freshLabel('live',30),G.freshLabel('live',500),G.freshLabel('live',null),G.freshLabel('sim',null),G.freshLabel('delayed',10),G.freshLabel('eod',100)];
const rows=[{symbol:'A',rsi:25,vol_ratio:2,sector:'Banks',action:'BUY'},{symbol:'B',rsi:50,vol_ratio:2,sector:'IT',action:'NONE'},{symbol:'C',rsi:20,vol_ratio:.5,sector:'Banks'},{symbol:'D',sector:'IT'}];
out.all=G.runScan(rows,[{f:'rsi',op:'<',v:'30'},{f:'vol_ratio',op:'>',v:'1'}],'all').map(r=>r.symbol);
out.any=G.runScan(rows,[{f:'rsi',op:'<',v:'30'},{f:'sector',op:'=',v:'it'}],'any').map(r=>r.symbol);
out.none=G.runScan(rows,[],'all').length;out.contains=G.runScan(rows,[{f:'action',op:'contains',v:'bu'}],'all').map(r=>r.symbol);
const h=G.parseHoldings('Instrument,Qty.,Avg. cost\nRELIANCE.NS,10,"2,450.50"\nTCS,5,3900\nTCS,5,4100\nBAD,0,5\n');
out.h=h.rows;out.herr=h.errors.length;
out.h2=G.parseHoldings('INFY,3,1500').rows;out.h3=G.parseHoldings('').errors.length;
console.log(JSON.stringify(out));
