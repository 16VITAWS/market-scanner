/* SHOONYA LOGIN BAR: on every screen. Tells you plainly whether live prices need your Shoonya login, the network is weak, or the laptop runner is closed,
   and always offers the login button when logging in could be the fix (also on a weak network). It never logs in for you and never types a password. */
(function(){
'use strict';
if(typeof LIVE_URL==='undefined')return;
try{if(new URLSearchParams(location.search).get('embed')==='1')return}catch(e){}
const SEEN='vision2:runner_seen',esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let bar=null,busy=false,hideUntil=0,warned=false,lastKey='';
const seen=()=>{try{return !!localStorage.getItem(SEEN)}catch(e){return false}};
function setH(h){try{document.documentElement.style.setProperty('--shbar-h',h+'px')}catch(e){}}
function css(){if(document.getElementById('shBarCss'))return;const st=document.createElement('style');st.id='shBarCss';
 st.textContent='@keyframes shPulse{0%{box-shadow:0 0 0 0 #2FE39A99}70%{box-shadow:0 0 0 12px #2FE39A00}100%{box-shadow:0 0 0 0 #2FE39A00}}.top{top:var(--shbar-h,0px)!important}@media(min-width:901px){nav.side{top:calc(var(--toph,60px) + var(--shbar-h,0px))!important;height:calc(100vh - var(--toph,60px) - var(--shbar-h,0px))!important}}';document.head.appendChild(st)}
function mk(){if(bar)return bar;css();bar=document.createElement('div');bar.id='shBar';bar.style.cssText='position:sticky;top:0;z-index:9999;display:none;padding:9px 14px;font:600 14px system-ui,sans-serif;align-items:center;gap:12px;flex-wrap:wrap;border-bottom:2px solid #0006';document.body.insertBefore(bar,document.body.firstChild);try{new ResizeObserver(()=>setH(bar.style.display==='none'?0:bar.offsetHeight)).observe(bar)}catch(e){}return bar}
async function probe(){const t0=performance.now(),c=new AbortController(),to=setTimeout(()=>c.abort(),15000);
 try{const r=await fetch(LIVE_URL+'/api/ping',{signal:c.signal,cache:'no-store'});clearTimeout(to);let j=null;try{j=await r.json()}catch(e){}
  if(j&&j.feed)return {ok:true,feed:j.feed};
  const s=typeof laptopState==='function'?await laptopState():null;return s?{ok:true,feed:s.feed||{}}:{ok:false,why:'noreply'}}
 catch(e){clearTimeout(to);return {ok:false,why:(performance.now()-t0)>=14000?'slow':'closed'}}}
// what to show for a probe result -> {level:'ok'|'warn'|'bad'|'none', msg, login:boolean, key}
function decide(res,wasSeen){
 if(res.ok){const f=res.feed||{},st=f.state||'?';
  if(st==='NEEDS LOGIN'||f.login_needed)return {level:'bad',login:true,key:'login',msg:'🔑 Shoonya login needed - live prices, live charts and the 5-minute strategy are OFF until you log in.'+(f.network==='SLOW'?' (Your network is also weak, so the login page may take a moment.)':'')};
  if(st==='LIVE'||/^CONNECTED/.test(st))return {level:'none',key:'live'};
  if(st==='NOT STARTED')return {level:'warn',login:true,key:'ns',msg:'Shoonya is not connected yet. Log in to start live prices.'};
  return {level:'warn',login:true,key:'feed-'+st,msg:`Live feed is ${esc(st.toLowerCase())}${f.network==='SLOW'?' - weak network':''}. It keeps retrying by itself; if it does not come back within a minute, log in to Shoonya again.`}}
 if(!wasSeen)return {level:'none',key:'unseen'};
 if(res.why==='closed')return {level:'bad',login:false,key:'closed',msg:'The laptop runner is not running (or this browser cannot reach it). Double-click VISION-LIVE.bat on the laptop, then log in to Shoonya here.'};
 return {level:'warn',login:true,key:'slow',msg:'Weak network: the laptop runner is answering slowly. Still trying. You can log in to Shoonya now - the login page opens on the laptop.'}}
function paint(d){const b=mk();if(d.level==='none'){b.style.display='none';setH(0);document.title=document.title.replace(/^🔑 /,'');return}
 if(b.previousElementSibling&&b.parentNode)b.parentNode.insertBefore(b,b.parentNode.firstChild);b.style.display='flex';setH(b.offsetHeight);b.style.background=d.level==='bad'?'#7a1020':'#6b4a00';b.style.color='#fff';
 b.innerHTML=`<span style="flex:1;min-width:220px">${d.msg}</span>${d.login?'<a id="shGo" href="'+LIVE_URL+'/shoonya/login" target="_blank" rel="noopener" style="background:#2FE39A;color:#04120C;padding:9px 18px;border-radius:10px;text-decoration:none;font-weight:900;font-size:15px;animation:shPulse 1.6s infinite;box-shadow:0 0 0 0 #2FE39A99">🔑 Login to Shoonya</a>':''}<button id="shRetry" style="background:#ffffff22;color:#fff;border:1px solid #fff6;border-radius:8px;padding:6px 10px;cursor:pointer">Check again</button>`;
 const go=b.querySelector('#shGo');if(go)go.onclick=e=>{const w=window.open(LIVE_URL+'/shoonya/login','shoonyaLogin','width=520,height=720');if(w){e.preventDefault();try{window.LIVE_POP=w}catch(x){}if(typeof LIVE_POP!=='undefined')try{LIVE_POP=w}catch(x){}if(typeof toast==='function')toast('Log in on Shoonya\'s page - this window closes by itself when done')}};
 b.querySelector('#shRetry').onclick=()=>tick(true);
 if(d.key==='login'&&!/^🔑 /.test(document.title))document.title='🔑 '+document.title}
async function tick(force){if(busy&&!force)return;busy=true;try{const was=seen(),res=await probe();if(res.ok){try{localStorage.setItem(SEEN,String(Date.now()))}catch(e){}}
  const d=decide(res,was||res.ok);
  if(d.key!=='login'&&typeof LIVE_POP!=='undefined'&&LIVE_POP&&!LIVE_POP.closed&&res.ok&&(res.feed||{}).state==='LIVE'){try{LIVE_POP.close()}catch(e){}try{LIVE_POP=null}catch(e){}if(typeof toast==='function')toast('Logged in to Shoonya - live prices on')}
  lastKey=d.key;paint(d)}finally{busy=false}}
function start(){mk();tick();setInterval(tick,5000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)tick(true)});window.addEventListener('online',()=>tick(true))}
window.SHBAR={decide,probe,tick};
if(document.body)start();else document.addEventListener('DOMContentLoaded',start);
})();
