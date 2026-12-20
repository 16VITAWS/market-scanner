/* PRIVATE ACCOUNTS: sign-in page first, then each person sees only their own manual paper trades and setups.
   Uses free Firebase Authentication (email + password) and Firestore. Access rules are in firestore.rules (uid-only), so privacy does not
   depend on this page. The automatic paper-trading results are shared market research and stay the same for everyone.
   If docs/firebase-config.js has no apiKey, accounts are OFF and nothing here runs. Never touches the live runner or any order. */
(function(){
'use strict';
const CFG=window.FIREBASE_CONFIG||{};
const USER_KEYS=['manual_uv','scan_acct','scan_risk','scan_rr'];       // per-person data (keys in store, prefix vision2:)
const PFX='vision2:';
window.ACCOUNTS={on:!!CFG.apiKey||!!window.__ACCOUNTS_ADAPTER,user:null,admin:false,pending:0};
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
    go.disabled=true;er.textContent='';try{const lk=lockLeft();if(mode==='in'&&lk>0)throw new Error('LOCKED:'+lk);if(mode==='in'){try{await AD.signIn(em,pw);fails(0)}catch(x){fails(1);throw x}}else if(mode==='up')await AD.signUp(em,pw);else{await AD.reset(em);er.style.color='#2FE39A';er.textContent='If that email has an account, a reset link is on its way.'}}
    catch(x){er.style.color='#FF5C7A';er.textContent=nice(x)}go.disabled=false}};
const nice=x=>{const c=String(x&&x.code||x&&x.message||x);const lm=/^(?:Error: )?LOCKED:(\d+)/.exec(c);if(lm)return 'Too many wrong attempts. Try again in '+Math.ceil(+lm[1]/60)+' min.';return /invalid-credential|wrong-password|user-not-found/.test(c)?'Email or password is not correct.':/email-already/.test(c)?'That email already has an account. Sign in instead.':/weak-password/.test(c)?'Choose a longer password (at least 8 characters).':/too-many/.test(c)?'Too many tries. Wait a few minutes.':/network/.test(c)?'No internet connection to the sign-in service.':'Could not complete that. '+c}
const lget=k=>{try{return localStorage.getItem(PFX+k)}catch(e){return null}};
const lset=(k,v)=>{try{v==null?localStorage.removeItem(PFX+k):localStorage.setItem(PFX+k,v)}catch(e){}};

/* sign-in protection: 5 wrong passwords lock this browser's sign-in for 5 minutes (Firebase also rate-limits on its side) */
const fails=n=>{try{const o=JSON.parse(lget('login_fail')||'{}');if(!n){lset('login_fail',null);return}o.n=(o.n||0)+1;o.t=Date.now();if(o.n>=5){o.until=Date.now()+300000;o.n=0}lset('login_fail',JSON.stringify(o));try{window.AUDIT&&AUDIT.log('login_failed','wrong password')}catch(e){}}catch(e){}};
const lockLeft=()=>{try{const o=JSON.parse(lget('login_fail')||'{}');return o.until&&o.until>Date.now()?Math.round((o.until-Date.now())/1000):0}catch(e){return 0}};
const collect=()=>{const o={};USER_KEYS.forEach(k=>{const v=lget(k);if(v!=null)o[k]=v});return o};
const wipe=()=>USER_KEYS.forEach(k=>lset(k,null));
async function push(){if(!AD||!ACCOUNTS.user||applying)return;try{await AD.save(ACCOUNTS.user.uid,{keys:collect(),updated:new Date().toISOString()})}catch(e){console.warn('accounts: save failed',e)}}
const later=()=>{clearTimeout(pushT);pushT=setTimeout(push,1200)};
if(window.store&&typeof store.set==='function'){const orig=store.set;store.set=function(k,v){const r=orig.apply(this,arguments);if(USER_KEYS.includes(k))later();return r}}
const isAdmin=e=>!!CFG.adminEmail&&String(e||'').toLowerCase()===String(CFG.adminEmail).toLowerCase();
function waiting(email){gate.innerHTML='<form><h2>Waiting for owner approval</h2><p>'+String(email).replace(/[<>&]/g,'')+' is registered. The owner must approve this account before anything opens. Ask the owner, then sign in again.</p><button type="button" id="acW">Sign out</button></form>';if(!gate.isConnected)document.body.appendChild(gate);gate.querySelector('#acW').onclick=()=>AD.signOut()}
async function onUser(u){
  if(u&&CFG.requireApproval&&!isAdmin(u.email)&&AD.getReg){let ok=false;try{const r=await AD.getReg(u.uid);if(!r){await AD.setReg(u.uid,{email:u.email,approved:false,created:new Date().toISOString()})}else ok=!!r.approved}catch(e){console.warn('accounts: approval check failed',e)}
    if(!ok){ACCOUNTS.user=null;try{window.AUDIT&&AUDIT.log('login_waiting_approval',u.email)}catch(e){}waiting(u.email);return}}
  if(u){ACCOUNTS.admin=isAdmin(u.email);try{window.AUDIT&&AUDIT.log('signed_in',u.email)}catch(e){}}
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
    save:(uid,data)=>Fs.setDoc(Fs.doc(db,'users',uid,'data','state'),data),
    getReg:async uid=>{const s=await Fs.getDoc(Fs.doc(db,'registrations',uid));return s.exists()?s.data():null},setReg:(uid,d)=>Fs.setDoc(Fs.doc(db,'registrations',uid),d),
    listReg:async()=>(await Fs.getDocs(Fs.collection(db,'registrations'))).docs.map(d=>({uid:d.id,...d.data()})),approve:(uid,yes)=>Fs.updateDoc(Fs.doc(db,'registrations',uid),{approved:!!yes,decided:new Date().toISOString()})}}
ACCOUNTS.signOut=async()=>{try{window.AUDIT&&AUDIT.log('signed_out',(ACCOUNTS.user||{}).email||'')}catch(e){};await push();if(AD)await AD.signOut()};
ACCOUNTS.registrations=async()=>AD&&AD.listReg&&ACCOUNTS.admin?AD.listReg():[];
ACCOUNTS.approve=async(uid,yes)=>{if(!ACCOUNTS.admin||!AD.approve)throw new Error('owner only');try{window.AUDIT&&AUDIT.log(yes===false?'user_blocked':'user_approved',uid)}catch(e){}return AD.approve(uid,yes!==false)};
/* idle auto sign-out (minutes kept in this browser; 0 = never). Default 30. */
let idleAt=Date.now();['click','keydown','mousemove','touchstart','scroll'].forEach(ev=>addEventListener(ev,()=>{idleAt=Date.now()},{passive:true}));
setInterval(()=>{if(!ACCOUNTS.user)return;const m=+(lget('idle_min')==null?30:lget('idle_min'));if(m>0&&Date.now()-idleAt>m*60000){try{window.AUDIT&&AUDIT.log('idle_signout',m+' min')}catch(e){};ACCOUNTS.signOut()}},15000);
document.body.appendChild(gate);gate.innerHTML='<form><h2>16VITAWS AI</h2><p>Loading sign-in…</p></form>';
(async()=>{try{AD=window.__ACCOUNTS_ADAPTER||await firebaseAdapter()}catch(e){gate.innerHTML='<form><h2>Sign-in service unavailable</h2><p>The sign-in service could not be loaded ('+String(e.message||e).replace(/[<>&]/g,'')+'). Check your internet connection and reload. Nothing is shown until you can sign in.</p></form>';return}
  AD.onChange(onUser)})();
})();
