/* MY DESK: put any portal screen in a window and move / resize it wherever you want, like a trading terminal. Each window is the normal screen
   (same data, same live prices), shown inside a frame. Positions are saved in this browser. Nothing here trades or estimates data. */
(function(){
'use strict';
// frame mode: a screen opened inside a Desk window hides the menu and top bar
try{if(new URLSearchParams(location.search).get('embed')==='1'){const st=document.createElement('style');st.textContent='.top,nav.side,#disc,.foot,#subnav,#modeStrip,#rtbar,.rtbar{display:none!important}.wrap{display:block!important}main{padding:6px!important;max-width:none!important}body{padding-bottom:0!important}';document.head.appendChild(st);window.__EMBED=true}}catch(e){}
if(typeof SECTIONS==='undefined'||typeof MODULES==='undefined')return;
SECTIONS.push(['desk','My Desk','🪟']);
const E=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const sget=(k,d)=>{try{const v=store.get(k);return v==null?d:(typeof v==='string'?JSON.parse(v):v)}catch(e){return d}};
const D={w:null};
const names=()=>SECTIONS.filter(s=>s[0]!=='desk').map(s=>[s[0],(window.MENU&&window.MENU.names&&window.MENU.names[s[0]])||s[1],s[2]]);
const save=()=>{try{store.set('desk_v1',JSON.stringify(D.w))}catch(e){}};
const DEF=[{id:'charts',x:0,y:0,w:760,h:520},{id:'screener',x:770,y:0,w:560,h:520},{id:'intraday',x:0,y:530,w:760,h:420},{id:'paper',x:770,y:530,w:560,h:420}];
function winHtml(w,i){const url=location.pathname+'?embed=1#'+w.id;
 return `<div class="dkW" data-i="${i}" style="left:${w.x}px;top:${w.y}px;width:${w.w}px;height:${w.h}px;z-index:${w.z||1}"><div class="dkT"><span>⠿</span><select data-sel>${names().map(([v,t,ic])=>`<option value="${E(v)}" ${v===w.id?'selected':''}>${E(ic||'')} ${E(t)}</option>`).join('')}</select><span style="flex:1"></span><button data-rl title="Reload this window">↻</button><button data-x title="Close window">✕</button></div><iframe src="${E(url)}" loading="lazy"></iframe></div>`}
function paint(){const el=$('#s-desk');if(!el)return;let fresh=false;if(!D.w){D.w=sget('desk_v1',null);if(!D.w){D.w=JSON.parse(JSON.stringify(DEF));fresh=true}}
 if(window.__EMBED){el.innerHTML='<p class="mut">Open My Desk from the main page.</p>';return}
 el.innerHTML=`<style>#dkA{position:relative;min-height:70vh;height:calc(100vh - 190px);overflow:auto;background:#070d1a;border:1px solid #1B2C48;border-radius:8px}.dkW{position:absolute;background:#0B1424;border:1px solid #2a3d63;border-radius:8px;overflow:hidden;resize:both;display:flex;flex-direction:column;min-width:260px;min-height:160px;box-shadow:0 4px 18px #0008}.dkT{display:flex;gap:6px;align-items:center;padding:4px 8px;background:#13203a;cursor:move;user-select:none}.dkT select{background:#071120;color:#fff;border:1px solid #1B2C48;border-radius:5px;padding:2px 4px}.dkT button{background:none;border:0;color:#8aa0c4;cursor:pointer;font-size:14px}.dkW iframe{flex:1;border:0;width:100%;background:#0B1220}.dk-drag iframe{pointer-events:none}</style>
 <h1>My Desk <small class="mut">${D.w.length} window${D.w.length===1?'':'s'}</small></h1>
 <div class="row" style="gap:6px;flex-wrap:wrap;margin-bottom:8px"><select id="dkAdd"><option value="">＋ Add a screen…</option>${names().map(([v,t,ic])=>`<option value="${E(v)}">${E(ic||'')} ${E(t)}</option>`).join('')}</select>
 <button class="btn sm grey" id="dkTile">Tile windows</button><button class="btn sm grey" id="dkReset">Reset desk</button><span class="mut">Drag a window by its top bar · drag its bottom-right corner to resize · every window shows live data from the same laptop runner. Keep it to about 6 windows.</span></div>
 <div id="dkA">${D.w.map(winHtml).join('')}</div>`;if(fresh){tile(true);return}wire(el)}
function tile(noPaint){const A=$('#dkA');const n=D.w.length,c=n<=1?1:n<=4?2:3,r=Math.ceil(n/c),W=Math.max(300,Math.floor(((A?A.clientWidth:1200)-10)/c)-8),H=Math.max(260,Math.floor(((A?A.clientHeight:700)-10)/r)-8);D.w.forEach((w,k)=>{w.x=(k%c)*(W+8)+4;w.y=Math.floor(k/c)*(H+8)+4;w.w=W;w.h=H});save();paint()}
function wire(el){const A=$('#dkA',el);let top=10;
 const rd=()=>{$$('.dkW',A).forEach(b=>{const w=D.w[+b.dataset.i];if(!w)return;w.x=b.offsetLeft;w.y=b.offsetTop;w.w=b.offsetWidth;w.h=b.offsetHeight});save()};
 $$('.dkW',A).forEach(b=>{const i=+b.dataset.i,w=D.w[i],bar=$('.dkT',b);
  bar.addEventListener('pointerdown',ev=>{if(ev.target.closest('select,button'))return;ev.preventDefault();b.style.zIndex=++top;w.z=top;A.classList.add('dk-drag');const sx=ev.clientX,sy=ev.clientY,ox=b.offsetLeft,oy=b.offsetTop;bar.setPointerCapture(ev.pointerId);
   const mv=e=>{b.style.left=Math.max(0,ox+e.clientX-sx)+'px';b.style.top=Math.max(0,oy+e.clientY-sy)+'px'},up=()=>{bar.removeEventListener('pointermove',mv);bar.removeEventListener('pointerup',up);A.classList.remove('dk-drag');rd()};bar.addEventListener('pointermove',mv);bar.addEventListener('pointerup',up)});
  $('[data-sel]',b).onchange=e=>{w.id=e.target.value;rd();paint()};$('[data-rl]',b).onclick=()=>{const f=$('iframe',b);f.src=f.src};$('[data-x]',b).onclick=()=>{D.w.splice(i,1);save();paint()};
  if(window.ResizeObserver){let t=null;new ResizeObserver(()=>{clearTimeout(t);t=setTimeout(rd,400)}).observe(b)}});
 $('#dkAdd',el).onchange=e=>{const v=e.target.value;if(!v)return;const n=D.w.length;D.w.push({id:v,x:20+n*24,y:20+n*24,w:640,h:460});save();paint()};
 $('#dkTile',el).onclick=()=>tile();
 $('#dkReset',el).onclick=()=>{D.w=JSON.parse(JSON.stringify(DEF));tile()}}
R.desk=async function(){paint()};
window.DESK={paint};
})();
