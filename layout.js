/* STEADY BARS + COLLAPSE ARROWS.
   1) The live status bar no longer changes size when its numbers change (fixed height, tabular digits, ages rounded to whole seconds/minutes).
   2) Every bar gets an arrow: click it and the bar folds away to give the trading area more room; click again to bring it back. Your choice is remembered. */
(function(){
'use strict';
// ages: whole seconds / minutes / hours instead of "4000.0 s"

const css=document.createElement('style');css.textContent=`
.rtbar{height:28px;min-height:28px;max-height:28px;flex-wrap:nowrap!important;overflow:hidden;white-space:nowrap;align-items:center}
.rtbar>span{flex:none;white-space:nowrap;font-variant-numeric:tabular-nums}
.rtbar .rt{display:inline-flex;align-items:center;gap:4px;min-width:96px;justify-content:flex-start}
.rtbar .rt.mode{min-width:170px}
.badges,.badges *{font-variant-numeric:tabular-nums}
.bar-tg{flex:none;cursor:pointer;border:1px solid var(--line,#24324d);background:#101a2c;color:#9FB6D0;border-radius:6px;font-size:11px;line-height:1;padding:3px 7px}
.bar-tg:hover{color:#fff;border-color:#38E1FF}
.top[data-c="1"] #badges,.top[data-c="1"] #rtbar,.top[data-c="1"] #rtTg,.top[data-c="1"] #installBtn,.top[data-c="1"] #refreshBtn,.top[data-c="1"] #lockBtn{display:none!important}
.top[data-c="1"]{padding-top:3px;padding-bottom:3px}
#rtbar[data-c="1"]{display:none!important}
#modeStrip[data-c="1"]{max-height:22px;overflow:hidden;padding-top:2px;padding-bottom:2px;white-space:nowrap}
#modeStrip[data-c="1"]>*:not(.bar-tg){display:none}
#modeStrip[data-c="1"]::after{content:"mode strip hidden";font-size:11px;opacity:.7;margin-left:8px}
#subnav[data-c="1"]{max-height:26px;overflow:hidden;padding-top:2px;padding-bottom:2px}
#subnav[data-c="1"]>*:not(.bar-tg){display:none}
#subnav[data-c="1"]::after{content:"section tabs hidden";font-size:11px;opacity:.7;margin-left:8px}
`;document.head.appendChild(css);
const get=k=>{try{return localStorage.getItem('bar_'+k)==='1'}catch(e){return false}},set=(k,v)=>{try{localStorage.setItem('bar_'+k,v?'1':'0')}catch(e){}};
function fixToph(){const t=document.querySelector('.top');if(t)document.documentElement.style.setProperty('--toph',t.offsetHeight+'px')}
function apply(el,k,btn){const c=get(k);if(c)el.setAttribute('data-c','1');else el.removeAttribute('data-c');if(btn)btn.textContent=c?'▾ show':'▴ hide';setTimeout(fixToph,30)}
function toggle(el,k,btn){set(k,!get(k));apply(el,k,btn)}
function mk(label,k,el,title){const b=document.createElement('button');b.className='bar-tg';b.type='button';b.title=title||'Fold this bar away / bring it back';b.addEventListener('click',e=>{e.stopPropagation();toggle(el,k,b)});b.dataset.k=k;return b}
function wireStatic(){
 const top=document.querySelector('.top'),rt=document.getElementById('rtbar');
 if(top&&!document.getElementById('topTg')){const b=mk('', 'top',top,'Hide / show the whole header (status chips and live bar)');b.id='topTg';top.appendChild(b);apply(top,'top',b);
  // in the collapsed state the button must still show
  const st=document.createElement('style');st.textContent='.top[data-c="1"] #topTg{display:inline-block}';document.head.appendChild(st)}
 if(top&&rt&&!document.getElementById('rtTg')){const b=mk('','rt',rt,'Hide / show only the live status line (data, algorithm, P&L, clock...)');b.id='rtTg';top.insertBefore(b,rt);apply(rt,'rt',b)}
}
function wireDynamic(){ // bars whose content is rebuilt: keep the arrow present
 [['modeStrip','mode'],['subnav','sub']].forEach(([id,k])=>{const el=document.getElementById(id);if(!el||el.hidden)return;if(!el.querySelector(':scope>.bar-tg')){const b=mk('',k,el);el.insertBefore(b,el.firstChild);apply(el,k,b)}else apply(el,k,el.querySelector(':scope>.bar-tg'))})}
function tick(){wireStatic();wireDynamic()}
new MutationObserver(()=>{clearTimeout(tick.t);tick.t=setTimeout(tick,60)}).observe(document.documentElement,{childList:true,subtree:true});
document.addEventListener('DOMContentLoaded',tick);setTimeout(tick,300);setInterval(tick,2000);
})();
