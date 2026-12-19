/* PRIVATE ACCOUNTS: sign-in page first, then each person sees only their own manual paper trades and setups.
   Uses free Firebase Authentication (email + password) and Firestore. Access rules are in firestore.rules (uid-only), so privacy does not
   depend on this page. The automatic paper-trading results are shared market research and stay the same for everyone.
   If docs/firebase-config.js has no apiKey, accounts are OFF and nothing here runs. Never touches the live runner or any order. */
(function(){
'use strict';
const CFG=window.FIREBASE_CONFIG||{};
const USER_KEYS=['manual_uv','scan_acct','scan_risk','scan_rr'];       // per-person data (keys in store, prefix vision2:)
const PFX='vision2:';
window.ACCOUNTS={on:!!CFG.apiKey||!!window.__ACCOUNTS_ADAPTER,user:null};
if(!window.ACCOUNTS.on)return;
const st=document.createElement('style');
st.textContent=`#acctGate{position:fixed;inset:0;z-index:100000;background:#071120;color:#E7F0FF;display:flex;align-items:center;justify-content:center;padding:16px;font-family:inherit}
#acctGate form{width:100%;max-width:380px;background:#0B1424;border:1px solid #1B2C48;border-radius:14px;padding:22px}
#acctGate h2{margin:0 0 4px}#acctGate p{color:#9FB6D0;font-size:13px;margin:4px 0 12px}
#acctGate input{width:100%;padding:10px;margin:4px 0 10px;background:#071120;color:inherit;border:1px solid #1B2C48;border-radius:8px;box-sizing:border-box}
#acctGate button{width:100%;padding:10px;border-radius:8px;border:0;font-weight:800;cursor:pointer;background:#2FE39A;color:#04120C;margin-top:4px}
#acctGate button.g{background:transparent;color:#9FB6D0;border:1px solid #1B2C48;margin-top:8px}#acctGate .e{color:#FF5C7A;font-size:13px;min-height:18px}
#acctBar{position:fixed;right:10px;bottom:10px;z-index:99999;background:#0B1424;border:1px solid #1B2C48;border-radius:20px;padding:5px 10px;font-size:12px;color:#9FB6D0}
#acctBar button{margin-left:8px;background:transparent;color:#2FE39A;border:1px solid #1F6A4A;border-radius:12px;cursor:pointer;font-size:12px}`;
document.head.appendChild(st);
let mode='in',AD=null,pushT=null,applying=false;
const gate=document.createElement('div');gate.id='acctGate';gate.setAttribute('role','dialog');
const draw=(msg)=>{gate.innerHTML=`<form id="acctForm"><h2>16VITAWS AI</h2><p>${mode==='in'?'Sign in to open your private trading workspace.':mode==='up'?'Create your private account (email + password, at least 8 characters).':'We will email you a link to set a new password.'}</p>
  <label>Email<input type="email" id="acEmail" autocomplete="email" required></label>
  ${mode==='reset'?'':'<label>Password<input type="password" id="acPw" autocomplete="'+(mode==='in'?'current':'new')+'-password" required minlength="8"></label>'}
  <div class="e" id="acErr">${msg||''}</div><button id="acGo">${mode==='in'?'Sign in':mode==='up'?'Create account':'Send reset email'}</button>
  ${mode!=='in'?'<button type="button" class="g" data-m="in">Back to sign in</button>':'<button type="button" class="g" data-m="up">Create a new account</button><button type="button" class="g" data-m="reset">Forgot password</button>'}
  <p style="margin-top:12px">Your manual practice trades are stored under your own account and no other user can read them. Real trading stays locked.</p></form>`;
  gate.querySelectorAll('[data-m]').forEach(b=>b.onclick=()=>{mode=b.dataset.m;draw()});
  gate.querySelector('form').onsubmit=async e=>{e.preventDefault();const em=gate.querySelector('#acEmail').value.trim(),pw=(gate.querySelector('#acPw')||{}).value,er=gate.querySelector('#acErr'),go=gate.querySelector('#acGo');
    go.disabled=true;er.textContent='';try{if(mode==='in')await AD.signIn(em,pw);else if(mode==='up')await AD.signUp(em,pw);else{await AD.reset(em);er.style.color='#2FE39A';er.textContent='If that email has an account, a reset link is on its way.'}}
    catch(x){er.style.color='#FF5C7A';er.textContent=nice(x)}go.disabled=false}};
const nice=x=>{const c=String(x&&x.code||x&&x.message||x);return /invalid-credential|wrong-password|user-not-found/.test(c)?'Email or password is not correct.':/email-already/.test(c)?'That email already has an account. Sign in instead.':/weak-password/.test(c)?'Choose a longer password (at least 8 characters).':/too-many/.test(c)?'Too many tries. Wait a few minutes.':/network/.test(c)?'No internet connection to the sign-in service.':'Could not complete that. '+c}
const lget=k=>{try{return localStorage.getItem(PFX+k)}catch(e){return null}};
const lset=(k,v)=>{try{v==null?localStorage.removeItem(PFX+k):localStorage.setItem(PFX+k,v)}catch(e){}};
const collect=()=>{const o={};USER_KEYS.forEach(k=>{const v=lget(k);if(v!=null)o[k]=v});return o};
const wipe=()=>USER_KEYS.forEach(k=>lset(k,null));
async function push(){if(!AD||!ACCOUNTS.user||applying)return;try{await AD.save(ACCOUNTS.user.uid,{keys:collect(),updated:new Date().toISOString()})}catch(e){console.warn('accounts: save failed',e)}}
const later=()=>{clearTimeout(pushT);pushT=setTimeout(push,1200)};
if(window.store&&typeof store.set==='function'){const orig=store.set;store.set=function(k,v){const r=orig.apply(this,arguments);if(USER_KEYS.includes(k))later();return r}}
async function onUser(u){
  if(!u){ACCOUNTS.user=null;wipe();bar(null);if(!gate.isConnected)document.body.appendChild(gate);mode='in';draw();return}
  ACCOUNTS.user={uid:u.uid,email:u.email};
  applying=true;
  try{if(lget('acct_uid')!==u.uid){wipe();lset('acct_uid',u.uid)}
    const d=await AD.load(u.uid);if(d&&d.keys){USER_KEYS.forEach(k=>{if(d.keys[k]!=null)lset(k,d.keys[k])})}else{later()}}
  catch(e){console.warn('accounts: load failed',e)}
  applying=false;gate.remove();bar(u.email);
  try{if(typeof show==='function')show((location.hash||'#home').slice(1)||'home')}catch(e){}}
function bar(email){let b=document.getElementById('acctBar');if(!email){if(b)b.remove();return}
  if(!b){b=document.createElement('div');b.id='acctBar';document.body.appendChild(b)}
  b.innerHTML=`${email.replace(/[<>&]/g,'')}<button id="acOut">Sign out</button>`;b.querySelector('#acOut').onclick=async()=>{await push();await AD.signOut()}}
/* Firebase adapter (loaded from Google's CDN only when configured). Tests can provide window.__ACCOUNTS_ADAPTER instead. */
async function firebaseAdapter(){
  const V='10.12.2',B='https://www.gstatic.com/firebasejs/'+V+'/';
  const [A,Au,Fs]=await Promise.all([import(B+'firebase-app.js'),import(B+'firebase-auth.js'),import(B+'firebase-firestore.js')]);
  const app=A.initializeApp(CFG),auth=Au.getAuth(app),db=Fs.getFirestore(app);
  return{signIn:(e,p)=>Au.signInWithEmailAndPassword(auth,e,p),signUp:(e,p)=>Au.createUserWithEmailAndPassword(auth,e,p),reset:e=>Au.sendPasswordResetEmail(auth,e),signOut:()=>Au.signOut(auth),
    onChange:cb=>Au.onAuthStateChanged(auth,cb),load:async uid=>{const s=await Fs.getDoc(Fs.doc(db,'users',uid,'data','state'));return s.exists()?s.data():null},
    save:(uid,data)=>Fs.setDoc(Fs.doc(db,'users',uid,'data','state'),data)}}
document.body.appendChild(gate);gate.innerHTML='<form><h2>16VITAWS AI</h2><p>Loading sign-in…</p></form>';
(async()=>{try{AD=window.__ACCOUNTS_ADAPTER||await firebaseAdapter()}catch(e){gate.innerHTML='<form><h2>Sign-in service unavailable</h2><p>The sign-in service could not be loaded ('+String(e.message||e).replace(/[<>&]/g,'')+'). Check your internet connection and reload. Nothing is shown until you can sign in.</p></form>';return}
  AD.onChange(onUser)})();
})();
