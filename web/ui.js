"use strict";
const app = document.querySelector("#app");
const modal = document.querySelector("#modal");
const toast = document.querySelector("#toast");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
const icon = (name, size=21) => `<svg class="icon" width="${size}" height="${size}" aria-hidden="true"><use href="./icons.svg#${name}"/></svg>`;
const amount = v => (v/100).toLocaleString("en-US", {maximumFractionDigits:2});
const sar = v => `<bdi>${amount(v)}</bdi> <small>ر.س</small>`;
const monthName = m => new Date(m+"-01T12:00:00").toLocaleDateString("ar-EG-u-nu-latn",{month:"long",year:"numeric"});
const shortDate = d => new Date(d+"T12:00:00").toLocaleDateString("ar-EG-u-nu-latn",{month:"short",day:"numeric"});
const palette = ["#148565","#efb855","#6698dc","#947bce","#e58465","#69b9bd","#d185ab","#858cc8","#97a79d"];
const symbols = ["Utensils","Car","ShoppingBag","HeartPulse","GraduationCap","TicketPercent","ReceiptText","House","Package"];
const emotions = ["سعيد","حزين","متوتر","ملل"];
const moodIcons = ["Smile","Frown","BrainCircuit","Meh"];
const pages = {
  home:["House","نظرة عامة"], expenses:["Wallet","المصروفات"], insights:["ChartPie","التحليل"],
  offers:["Tag","العروض"], settings:["Settings","الإعدادات"], admin:["ShieldCheck","الإدارة"]
};
const questions = [
  ["saving_frequency","كم مرة تدخر جزءا من دخلك؟"],
  ["unplanned_purchase_frequency","كم مرة تشتري شيئا لم تخطط له؟"],
  ["budgeting_habit","أي وصف ينطبق على ميزانيتك؟"],
  ["Discount_influence","كم مرة يؤثر وجود خصم في قرارك بالشراء؟"],
  ["mood_influence","أثناء التسوق، كم مرة يؤثر مزاجك في قرارك بشراء شيء؟"],
  ["mood_shopping_frequency","كم مرة يكون مزاجك هو السبب في بدء التسوق؟"],
  ["purchase_regret_frequency","كم مرة تندم على مشترياتك؟"]
];
const frequency = {never:"أبدا",rarely:"نادرا",sometimes:"أحيانا",often:"غالبا",always:"دائما"};
const budget = {no_budget:"لا أضع ميزانية",budget_inconsistent:"أضع ميزانية وألتزم بها أحيانا",budget_followed:"أضع ميزانية وألتزم بها باستمرار"};
const fixedNames = {rent:"الإيجار أو قسط السكن",bills:"الفواتير",debt:"أقساط الديون دون قسط السكن",school:"الرسوم الدراسية لهذا الشهر",family:"مصاريف أخرى للمعالين"};
let data, month="", page="home", loginMode="login", importRows=[], toastTimer;
function brand(){
  return `<div class="brand"><img src="./refd-mark.png" alt=""><strong>رفد</strong></div>`;
}
function showToast(msg){
  clearTimeout(toastTimer);
  toast.textContent=msg;
  toast.hidden=false;
  toastTimer=setTimeout(()=>toast.hidden=true,4000);
}
async function request(action, body){
  if(window.refdBridge){
    const result=await window.refdBridge(action,body);
    if(result.status===401){modal.close();page="home";month="";signIn();}
    if(result.error)throw new Error(result.error);
    return result;
  }
  const opts = {headers:{"X-REFD":"1"}};
  if (body !== undefined){
    opts.method="POST";
    if (body instanceof FormData) opts.body=body;
    else {opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(body);}
  }
  const res = await fetch("/api/"+action,opts);
  if (res.status===401) {modal.close();page="home";month="";signIn();}
  if (res.status===413) throw new Error("حجم الملف أكبر من الحد المسموح.");
  const reply = await res.json();
  if (!res.ok) throw new Error(reply.error);
  return reply;
}
function button(text, action, symbol, style="primary"){
  return `<button type="button" class="btn ${style}" data-do="${action}">${symbol?icon(symbol,18):""}${text}</button>`;
}
function field(label,name,type="text",value="",extra=""){
  return `<label class="field">${label}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;
}
function numeric(label,name,value=""){
  const optional=Object.hasOwn(fixedNames,name);
  return `<label class="field">${label}<span class="money-input">
    <input data-money name="${name}" value="${esc(value)}" inputmode="decimal" dir="ltr" ${optional?"":"required"} placeholder="${name==="salary"?"مثلا 1500":"0.00"}" aria-describedby="err-${name}">
    <span>ر.س</span></span><small id="err-${name}" class="input-error" hidden></small></label>`;
}
function digits(value){
  return value.trim().replace(/[٠-٩۰-۹]/g,c=>String(c.charCodeAt(0)%16));
}
// Parse in halalas for the preview and the submitted amount. Never guess a malformed grouping.
function halalas(raw){
  const n=digits(raw).replace(/٫/g,".").replace(/[٬\u00a0 ]/g,",");
  if(!/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?$/.test(n))return null;
  const [whole,part=""]=n.replaceAll(",","").split(".");
  const value=Number(whole)*100+Number(part.padEnd(2,"0"));
  return value<=99999999900?value:null;
}
function inputValue(el,display=false){
  const raw=digits(el.value);
  const people=el.name==="dependents";
  let value=people?(/^\d{1,2}$/.test(raw)?Number(raw):null):(!raw&&!el.required?0:halalas(raw));
  let message="";
  if(value===null)message=people?"أدخل عددا صحيحا من 0 إلى 99.":!raw?"أدخل المبلغ بالريال.":"أدخل مبلغا مثل 3500 أو 3500.50 دون إشارة سالبة.";
  if((el.name==="amount"||el.name==="price")&&value===0){message="أدخل مبلغا أكبر من صفر.";value=null;}
  el.setCustomValidity(message);
  const notice=document.getElementById("err-"+el.name);
  if(notice && (display||!notice.hidden||!message)){
    notice.textContent=message;
    notice.hidden=!message;
    el.setAttribute("aria-invalid",String(!!message));
  }
  return value;
}
function options(values,current){
  return values.map(v=>`<option ${current===v?"selected":""} value="${esc(v)}">${esc(v)}</option>`).join("");
}
function submit(text,sym="ArrowLeft"){
  return `<p role="alert" class="error" hidden></p><button type="submit" class="btn primary">${text}${icon(sym,19)}</button>`;
}
function openModal(title,html){
  modal.innerHTML=`<div class="dialog-head"><h2>${esc(title)}</h2><button type="button" aria-label="إغلاق" data-do="close" class="square">${icon("X")}</button></div>${html}`;
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
}
// Keep the acceptance checks in sync with check_registration_password in mobile.py.
// Scores are local advice only. The password is sent only on submission.
const commonBases = new Set([
  "password","passw0rd","p@ssword","p@ssw0rd","passwords","qwerty","qwertyuiop",
  "asdfghjkl","qwertyui","qwertyuiopasdfghjkl","qweasd","qazwsx","qwerty123",
  "1q2w3e4r","1qaz2wsx","zxcvbnm","abc","abcabc","abcd","admin","administrator",
  "welcome","letmein","iloveyou","football","monkey","sunshine","princess","changeme",
  "refd","رفد","كلمةالمرور","كلمهمرور","كلمةمرور","كلمهالمرور","باسورد","الباسورد"
]);
function passwordKey(value) {
  const normalized=value.normalize("NFKC").toLowerCase().replace(/[٠-٩۰-۹]/g,d=>d.charCodeAt(0)&15)
    .replace(/[\p{White_Space}\p{Cf}]/gu,"");
  return normalized.replace(/^[\p{P}\p{S}]+|[\p{P}\p{S}]+$/gu,"") || normalized;
}
// The list is the same static file for every user. No input goes into the URL.
let blockedKeys, strengthTimer;
function loadPasswordChecks() {
  if (!blockedKeys) {
    blockedKeys=fetch("./password-checks.json?v=1",{credentials:"same-origin"})
      .then(r=>{if(!r.ok) throw Error("list"); return r.json()})
      .then(list=>{if(!Array.isArray(list)||!list.length) throw Error("list");return new Set(list)})
      .catch(()=>{blockedKeys=null;return null});
  }
  return blockedKeys;
}
async function listKey(text) {
  const bytes=new TextEncoder().encode(text);
  const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
  return [...hash.subarray(0,16)].map(b=>b.toString(16).padStart(2,"0")).join("");
}
function parts(pw) {
  const key=passwordKey(pw);
  const base=key.replace(/[\p{P}\p{S}0-9]+$/gu,"");
  return {key,base};
}
function isPattern(key) {
  if(!key || (key+key).indexOf(key,1)<key.length) return true;
  return ["0123456789","abcdefghijklmnopqrstuvwxyz","qwertyuiopasdfghjklzxcvbnm","ابتثجحخدذرزسشصضطظعغفقكلمنهوي"]
    .some(row=>[row,[...row].reverse().join("")].some(s=>s.repeat(2).includes(key)));
}
async function listedPassword(pw,key,base) {
  if(commonBases.has(key)||commonBases.has(base))return true;
  if(!window.crypto?.subtle)return null;
  const list=await loadPasswordChecks();
  if(!list)return null;
  const variants=new Set([pw.normalize("NFKC").toLowerCase(),key]);
  if(Array.from(base).length>=4)variants.add(base);
  const ids=await Promise.all([...variants].map(listKey));
  return ids.some(id=>list.has(id));
}
function passwordPanel() {
  return `<section class="pw-panel" id="pw-panel" aria-label="التحقق من كلمة المرور">
    <div class="pw-heading"><span>قوة كلمة المرور</span><strong id="pw-strength" role="status">لم تُكتب بعد</strong></div>
    <div class="pw-track" role="meter" aria-label="قوة كلمة المرور" aria-valuemin="0" aria-valuemax="4" aria-valuenow="0">
      <i></i><i></i><i></i><i></i>
    </div>
    <ul id="pw-checks">
      ${["من 15 إلى 128 حرفًا","تختلف عن اسمك","تختلف عن بريدك الإلكتروني","بلا تكرار أو تسلسل واضح","غير موجودة في قائمة الكلمات الشائعة والمسرّبة"].map(label=>
       `<li><span class="pw-mark" aria-hidden="true">${icon("Check",12)}</span><span class="pw-state"></span>${label}</li>`).join("")}
    </ul>
    <p id="pw-tip">جرّب عبارة طويلة من كلمات مختلفة. يمكنك استخدام العربية والمسافات.</p>
  </section>
  <div class="confirmation"><label class="field confirm-field" for="pw-confirm">تأكيد كلمة المرور</label>
  <div class="inputwrap confirm-wrap">${icon("LockKeyhole",19)}
    <input id="pw-confirm" type="password" autocomplete="new-password" required aria-describedby="pw-match" placeholder="أعد كتابة كلمة المرور">
    <button type="button" data-do="password" aria-label="إظهار تأكيد كلمة المرور">${icon("Eye",19)}</button>
  </div>
  <div id="pw-match" role="status" aria-live="polite"></div></div>`;
}
function displayScore(panel, level, label, tip) {
  const track=panel.querySelector(".pw-track");
  panel.dataset.level=String(level);
  track.setAttribute("aria-valuenow",String(level));
  track.setAttribute("aria-valuetext",label);
  for (const [idx,bar] of [...track.children].entries()) bar.classList.toggle("on",idx<level);
  const strength=panel.querySelector("#pw-strength"),hint=panel.querySelector("#pw-tip");
  if(strength.textContent!==label) strength.textContent=label;
  if(hint.textContent!==tip) hint.textContent=tip;
}

function updateMatch(form) {
  const confirm=form.querySelector('#pw-confirm');
  if(!confirm)return true;
  const entered=confirm.value, match=entered!=="" && entered===form.elements.password.value;
  const note=form.querySelector("#pw-match");
  const status=!entered?"pending":match?"pass":"fail";
  confirm.setCustomValidity(!entered||match?"":"كلمتا المرور لا تتطابقان.");
  confirm.setAttribute("aria-invalid",String(!!entered&&!match));
  if(note.dataset.state!==status) {
    note.dataset.state=status;
    note.innerHTML=!entered?"":match?icon("Check",16)+"كلمتا المرور متطابقتان":icon("X",16)+"كلمتا المرور لا تتطابقان";
  }
  return match;
}
function markRequirement(li,result) {
  const status=result==null?"pending":result?"pass":"fail";
  if(li.dataset.state===status)return;
  li.dataset.state=status;
  li.querySelector(".pw-state").textContent=({pending:"قيد التحقق، ",pass:"مستوفى، ",fail:"غير مستوفى، "})[status];
}
async function refreshPassword(form) {
  const panel=form.querySelector("#pw-panel");
  if(!panel)return true;
  updateMatch(form);
  clearTimeout(strengthTimer);
  const field=form.elements.password, name=form.elements.namedItem("name").value.trim(), email=form.elements.email.value.trim();
  const pw=field.value, size=Array.from(pw).length;
  const version=panel.checkVersion=(panel.checkVersion||0)+1;
  const rows=panel.querySelectorAll('li');
  const visible=size>0 && size<=128;
  const {key,base}=visible?parts(pw):{key:"",base:""};
  const differs=value=>{const part=passwordKey(value);return !part || (key!==part && base!==part)};
  const lengthOK=size>=15 && size<=128;
  const nameOK=differs(name);
  const emailOK=differs(email) && differs(email.split("@")[0]);
  const patternOK=!isPattern(key);
  const results=[size?lengthOK:null,visible&&name?nameOK:null,visible&&email?emailOK:null,visible?patternOK:null,null];
  results.forEach((v,i)=>markRequirement(rows[i],v));
  let problem=!lengthOK?"اكتب كلمة مرور من 15 إلى 128 حرفًا.":!nameOK?"اختر كلمة مرور تختلف عن اسمك.":!emailOK?"اختر كلمة مرور تختلف عن بريدك الإلكتروني.":!patternOK?"تجنّب التكرار والتسلسل الواضح.":"";
  field.setCustomValidity(size?problem:"");
  field.setAttribute("aria-invalid",String(!!size && !!problem));
  if(!size) {
    displayScore(panel,0,"لم تُكتب بعد","جرّب عبارة طويلة من كلمات مختلفة. يمكنك استخدام العربية والمسافات.");
    return false;
  }
  if(problem) displayScore(panel,1,"ضعيفة",problem);
  let listed=null;
  if(visible){
    try {listed=await listedPassword(pw,key,base)} catch {listed=null}
    if(!panel.isConnected||version!==panel.checkVersion||field.value!==pw)return false;
    markRequirement(rows[4],listed===null?null:!listed);
    if(listed && !problem) problem="اختر كلمة مرور أخرى. هذه الكلمة شائعة أو معروفة من تسريبات سابقة.";
  }
  field.setCustomValidity(problem);
  field.setAttribute("aria-invalid",String(!!problem));
  if(problem)displayScore(panel,1,"ضعيفة",problem);
  else if(typeof window.zxcvbn!=="function")displayScore(panel,0,"التقدير غير متاح","يتحقق رفد من الشروط عند إنشاء الحساب.");
  else {
    const tip=listed===null?"سيتحقق الخادم من قائمة الكلمات الشائعة عند التسجيل.":"";
    strengthTimer=setTimeout(()=>{
      if(!panel.isConnected||version!==panel.checkVersion)return;
      const guess=window.zxcvbn([...pw].slice(0,72).join(""),[name,email,email.split("@")[0],"refd","رفد"]);
      const level=Math.max(1,Math.min(guess.score,4));
      displayScore(panel,level,["","ضعيفة","متوسطة","جيدة","قوية"][level],
        tip || (level<3?"يمكنك تقويتها بإضافة كلمة غير متوقعة أو رقم أو رمز.":level===3?"جرّب إضافة كلمة أخرى لزيادة قوتها.":"استخدم كلمة المرور هذه لحساب رفد فقط."));
    },100);
  }
  return !problem;
}


function adminSignIn(){
  clearAccounts();
  app.scrollTop=0;
  app.innerHTML='<main class="admin-entry"><section class="box admin-box">'+brand()+
    '<h1>دخول الإدارة</h1><form id="adminlogin">'+
    field("اسم المستخدم","username","text","","required maxlength=128 autocomplete=username dir=ltr")+
    '<label class="field">كلمة المرور<span class="inputwrap">'+icon("LockKeyhole",19)+
    '<input type="password" dir="ltr" autocomplete="current-password" maxlength="128" name="password" required>'+
    '<button type="button" data-do="password" aria-label="إظهار كلمة المرور">'+icon("Eye",19)+'</button></span></label>'+
    submit("دخول لوحة الإدارة","ShieldCheck")+'</form></section></main>';
}
function signIn(){
  if(data?.adminPortal)return adminSignIn();
  clearTimeout(strengthTimer);
  app.scrollTop=0;
  const create=loginMode==="register";
  if(create)loadPasswordChecks();
  app.innerHTML=`<div class="login">
    <section class="entry"><div class="access">
      <div class="login-title">${brand()}
      <h1>${create?"أنشئ حسابك":"أهلا بعودتك"}</h1>
      <p class="intro">${create?"ابدأ بتنظيم مصروفاتك ومتابعة ميزانيتك":"سجل دخولك لمتابعة ميزانيتك ومصروفاتك"}</p></div>
      <div class="switch"><button data-do="login" class="${create?"":"active"}">تسجيل الدخول</button><button data-do="register" class="${create?"active":""}">حساب جديد</button></div>
      <form id="auth">
        ${create?field("الاسم","name","text","","required maxlength=45 autocomplete=name placeholder='اسمك'"):""}
        <label class="field">البريد الإلكتروني<span class="inputwrap">${icon("Mail",19)}<input type="email" name="email" autocomplete="email" placeholder="name@example.com" required maxlength="160"></span></label>
        <label class="field">كلمة المرور<span class="inputwrap">${icon("LockKeyhole",19)}<input name="password" type="password" ${create?'aria-describedby="pw-checks pw-tip"':'minlength="8"'} placeholder="${create?"15 حرفًا على الأقل":"••••••••"}" autocomplete="${create?"new-password":"current-password"}" required><button type="button" data-do="password" aria-label="إظهار كلمة المرور">${icon("Eye",19)}</button></span></label>
        ${create?passwordPanel():""}
        ${submit(create?"إنشاء الحساب":"تسجيل الدخول")}
      </form>
      <div class="or">أو جرب رفد بدون تسجيل</div>
      <div class="demo-choices">
        <button data-do="demo"><span>${icon("Smile",22)}</span><strong>حساب سارة</strong><small>مع تتبع المزاج</small></button>
        <button data-do="budgetdemo"><span>${icon("Wallet",22)}</span><strong>حساب نورة</strong><small>الميزانية فقط</small></button>
      </div>
      ${window.refdBridge?'<p class="demo-note">البيانات مؤقتة. استخدم بيانات افتراضية للتجربة.</p>':""}
    </div></section>
    <section class="showcase" aria-label="معاينة لواجهة رفد">
      <div class="promo"><div class="preview" aria-hidden="true">
        <div class="preview-card">
          <div class="row"><span>المتبقي هذا الشهر</span><span class="minticon">${icon("Wallet",22)}</span></div>
          <strong class="big">${sar(438000)}</strong>
          <div class="fakebars">${[32,46,34,55,68,46,80,65,57,86,100,72].map(h=>`<i style="height:${h}%"></i>`).join("")}</div>
          <div class="row tiny"><span>بداية الشهر</span><span>اليوم</span></div>
        </div>
        <div class="float save"><span class="coin">${icon("PiggyBank",26)}</span><div>الادخار<strong>${sar(120000)}</strong></div></div>
        <div class="float pie"><div class="miniring"></div><div>المصروفات<strong>${sar(242000)}</strong></div></div>
      </div>
      <h2>كيف توزع دخلك؟</h2><p>تابع مصروفاتك وتعرف على عادات الشراء من شهر إلى آخر.</p></div>
    </section></div>`;
}
function profileForm(){
  const p=data.profile, plan=data.plan||{}, selected=!!p.tracking;
  const hasBills=Object.keys(fixedNames).some(k=>plan[k]>0);
  return `<form id="profile" class="stack">
    <section class="box">
      <h2>بياناتك الشخصية</h2>
      <div class="grid2 demographics">
        <label class="field">الحالة الاجتماعية<select name="marital" required><option value="" disabled ${!p.marital?"selected":""}>اختر حالتك</option>${options(["أعزب","متزوج","مطلق","أرمل","أخرى"],p.marital)}</select></label>
        <label class="field">عدد الأشخاص الذين تعولهم<input name="dependents" inputmode="numeric" dir="ltr" value="${p.dependents??""}" required placeholder="إذا كنت تعول نفسك فقط اكتب 0" aria-describedby="err-dependents"><small id="err-dependents" class="input-error" hidden></small></label>
      </div>
    </section>
    <section class="box budget-setup">
      <div class="row"><h2>ميزانية ${monthName(month)}</h2>${icon("Wallet",22)}</div>
      ${numeric("إجمالي الدخل الشهري من جميع المصادر","salary",plan.salary==null?"":plan.salary/100)}
      <p class="income-help">اجمع ما يصلك هذا الشهر من راتب ومكافأة ودعم وأي دخل آخر. لا تحسب التحويل بين حساباتك. إذا لم يكن لديك دخل فأدخل 0.</p>
      <div class="income-example">${icon("Lightbulb",17)}<span>إذا كانت مكافأتك 1000 ريال ويصلك دعم 500 ريال فاكتب <strong>1500</strong>.</span></div>
      <div class="bills-toggle">
        <label class="checkrow"><input type="checkbox" name="hasBills" ${hasBills?"checked":""}><strong>لدي التزامات شهرية</strong></label>
        <p class="hint">مثل السكن والفواتير والأقساط والرسوم الدراسية.</p>
      </div>
      <fieldset id="fixedFields" ${hasBills?"":"hidden disabled"}>
        <p class="hint">أدخل قسط هذا الشهر فقط دون إجمالي الدين. اترك ما لا ينطبق عليك فارغا. لا تسجل المبلغ نفسه في أكثر من بند أو ضمن مصروفاتك اليومية.</p>
        <div class="grid2">${Object.entries(fixedNames).map(([k,label])=>numeric(label,k,plan[k]?plan[k]/100:"")).join("")}</div>
      </fieldset>
      <div class="total" id="estimate" aria-live="polite"></div>
      <small class="carryover">يستخدم رفد نفس الدخل والالتزامات للأشهر التالية حتى تعدلها من الإعدادات.</small>
    </section>
    <section class="box tracking-box">
      <label class="checkrow"><input type="checkbox" name="tracking" ${selected?"checked":""}><strong>تحليل عادات الشراء وتتبع المزاج</strong><small>اختياري</small></label>
      <p class="hint">عند التفعيل تجيب عن 7 أسئلة. يمكنك متابعة ميزانيتك بدونها.</p>
      ${selected?'<p class="warning" id="trackingWarning" hidden>حفظ التغييرات بعد إيقاف التتبع يمسح إجاباتك والمشاعر المسجلة.</p>':""}
      <fieldset id="questions" ${selected?"":"hidden disabled"}>
        <div class="row behavior-intro"><strong>عاداتك في الشراء والادخار</strong><small id="answered"></small></div>
        ${questions.map(([key,label],i)=>`<fieldset class="question"><legend>${i+1}. ${label}</legend>
          <div class="choice ${key==="budgeting_habit"?"budget-options":"frequencies"}">${Object.entries(key==="budgeting_habit"?budget:frequency).map(([v,t])=>`<label><input type="radio" name="${key}" value="${v}" required ${data.answers?.[key]===v?"checked":""}><span>${t}</span></label>`).join("")}</div></fieldset>`).join("")}
        <label class="checkrow"><input name="shareBudget" type="checkbox"><strong>توصيات من Nemotron لهذا الشهر</strong><small>اختياري</small></label>
        <p class="hint">أوافق على إرسال إجاباتي السبع ونتيجة التحليل وملخص ميزانيتي إلى Nemotron عبر OpenRouter عند الحفظ هذه المرة فقط. يشمل الملخص الدخل وإجمالي الالتزامات والمصروفات والمتبقي وأكبر فئة إنفاق ومبلغها. يمكنك استخدام التوصيات المحفوظة دون إرسال أي بيانات.</p>
      </fieldset>
    </section>
    ${submit(data.plan?"حفظ التعديلات":"حفظ ومتابعة","Check")}</form>`;
}
function estimate(){
  const form=document.querySelector("#profile");
  if(!form)return;
  const fields=form.elements;
  const bills=fields.hasBills.checked;
  const container=document.querySelector("#fixedFields");
  container.disabled=container.hidden=!bills;
  const family=fields.family;
  const people=inputValue(fields.dependents);
  const hideFamily=(!people&&!family.value.trim());
  family.closest("label").hidden=family.disabled=hideFamily;
  if(bills&&!hideFamily&&people===0&&inputValue(family)>0){
    const warning="أدخل عدد المعالين أو اترك مبلغ مصاريفهم فارغا.";
    family.setCustomValidity(warning);
    document.querySelector("#err-family").textContent=warning;
    document.querySelector("#err-family").hidden=false;
  }else inputValue(family);
  const income=inputValue(fields.salary);
  const costs=Object.keys(fixedNames).map(k=>bills&&!fields[k].disabled?inputValue(fields[k]):0);
  const total=document.querySelector("#estimate");
  const valid=income!==null&&!costs.includes(null);
  total.hidden=!valid;
  if(valid){
    const left=income-costs.reduce((sum,v)=>sum+v,0);
    total.classList.toggle("shortfall",left<0);
    total.innerHTML=`<span>${left<0?"تتجاوز الالتزامات دخلك بمقدار":"المتاح بعد الالتزامات"}</span><strong>${sar(Math.abs(left))}</strong>`;
  }
  const answered=questions.filter(([key])=>!!fields[key].value).length;
  document.querySelector("#answered").textContent=`أجبت عن ${answered} من 7`;
  const warning=document.querySelector("#trackingWarning");
  if(warning)warning.hidden=fields.tracking.checked;
}
function nav(){
  return Object.entries(pages).filter(([id])=>id!=="admin"||data.admin).map(([id,[symbol,title]])=>
    `<button class="navitem ${page===id?"current":""}" data-do="nav:${id}" ${page===id?'aria-current="page"':""}>${icon(symbol)}<span>${title}</span></button>`).join("");
}
function attachment(){
  if(!window.refdBridge){
    return `<a class="btn outline" href="/api/monthly?month=${month}" download="REFD-${month}.pdf">${icon("Download",18)}تحميل التقرير</a>`;
  }
  return button("تحميل التقرير","pdf","Download","outline");
}
async function downloadReport(){
  const {ready}=await request("monthly?month="+month+"&format=json");
  if(!ready)throw new Error("تعذر إعداد التقرير. حاول مرة أخرى.");
}
function header(){
  const changing=!["settings","admin","offers"].includes(page);
  return `<header><div><div class="eyebrow">${page==="home"?"أهلا "+esc(data.name.split(" ")[0])+"،":"رفد"}</div><h1>${pages[page][1]}</h1></div>
    <div class="tools">
    ${changing?`<div class="month"><button data-do="prev" aria-label="الشهر السابق">${icon("ChevronRight",17)}</button>
      <label>${monthName(month)}<input type="month" aria-label="اختر الشهر" min="1900-01" max="${data.today.slice(0,7)}" value="${month}"></label>
      <button data-do="next" aria-label="الشهر التالي" ${month>=data.today.slice(0,7)?"disabled":""}>${icon("ChevronLeft",17)}</button></div>`:""}
    ${page==="home"||page==="expenses"?button("إضافة مصروف","add","Plus"):page==="insights"?attachment():""}</div></header>`;
}
function render(){
  if(data.adminPortal){
    if(!data.admin)return adminSignIn();
    app.innerHTML=adminShell();
    if(adminTab==="settings")readAccounts();
    return;
  }
  if(data.signedIn===false){signIn();return;}
  if(!data.plan){
    app.innerHTML=`<div class="setup"><div class="row">${brand()}${button("خروج","logout","LogOut","textbtn")}</div>
    <h1>أهلا ${esc(data.name)}</h1><p class="intro">أدخل بياناتك ودخلك لتبدأ متابعة ميزانيتك.</p>${profileForm()}</div>`;
    estimate();return;
  }
  const body={home:homePage,expenses:expensePage,insights:insightsPage,offers:offersPage,settings:settingsPage,admin:adminPage};
  app.innerHTML=`<div class="shell"><aside>${brand()}<nav>${nav()}</nav>
    <div class="identity"><span class="avatar">${esc(data.name[0])}</span><div><strong>${esc(data.name)}</strong><small>${data.demo?"حساب تجريبي":"حساب شخصي"}</small></div><button data-do="logout" aria-label="تسجيل الخروج">${icon("LogOut",19)}</button></div></aside>
    <div class="stage"><div class="mobiletop">${brand()}<div class="row">${data.demo?'<small>حساب تجريبي</small>':""}<button data-do="nav:settings" aria-label="الملف الشخصي" class="avatar">${esc(data.name[0])}</button></div></div>
    ${header()}${data.alert&&["home","expenses"].includes(page)?`<div class="warning">${icon("BellRing",19)}${data.alert}</div>`:""}${body[page]()}</div></div>`;
  if(page==="admin"&&adminTab==="settings")readAccounts();
  estimate();
}
async function refresh(){
  data=await request("state?month="+encodeURIComponent(month));
  if(!window.refdBridge&&new URLSearchParams(location.search).get("view")==="admin")data.adminPortal=true;
  month=data.month||"";
  if(!data.admin&&page==="admin")page="home";
  adminUnavailable=false;
  if(!data.admin){adminTab="overview";offerScope="all";offerQuery="";}
  render();
}
function lineChart(){
  const end=month===data.today.slice(0,7)?+data.today.slice(-2):new Date(+month.slice(0,4),+month.slice(-2),0).getDate();
  const days=Array.from({length:Math.min(7,end)},(_,i)=>end-Math.min(7,end)+i+1);
  const totals=days.map(day=>data.items.reduce((sum,t)=>sum+(+t.date.slice(-2)===day?t.amount:0),0));
  const peak=Math.max(1,...totals);
  const points=totals.map((v,i)=>[days.length===1?150:5+i*290/(days.length-1),90-v*77/peak]);
  let path="M"+points[0].join(" ");
  for(let i=1;i<points.length;i++){
    const [x,y]=points[i], [x0,y0]=points[i-1];
    path+=` C ${(x+x0)/2} ${y0}, ${(x+x0)/2} ${y}, ${x} ${y}`;
  }
  return `<div class="trend"><div class="row"><span>الإنفاق اليومي</span><small>${days.length===7?"آخر 7 أيام":"من بداية الشهر"}</small></div>
    <svg viewBox="0 0 300 97" preserveAspectRatio="none" role="img" aria-label="مبالغ الإنفاق بالريال للأيام المعروضة ${totals.map(amount).join("، ")}">
      <defs><linearGradient id="fade" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#c9ec86" stop-opacity=".39"/><stop offset="1" stop-color="#c9ec86" stop-opacity="0"/></linearGradient></defs>
      <path d="M5 13H295 M5 51H295 M5 90H295" stroke="#ffffff33" stroke-dasharray="3 4"/>
      <path d="${path} L295 97 H5 Z" fill="url(#fade)"/><path d="${path}" fill="none" stroke="#d2f698" stroke-width="2.7"/>
      ${points.map(([x,y],i)=>`<circle cx="${x}" cy="${y}" r="3.6" fill="#d2f698" stroke="#155947" stroke-width="1.5"><title>${amount(totals[i])} ريال</title></circle>`).join("")}
    </svg><div class="daylabels" dir="ltr">${days.map(d=>`<span>${d}</span>`).join("")}</div></div>`;
}
function balance(){
  const used=data.fixed+data.spent, salary=data.plan.salary;
  const pct=salary?Math.round(100*used/salary):0;
  return `<section class="balance"><div class="balance-info"><div class="flex">${icon("Wallet",21)} ${data.left<0?"العجز هذا الشهر":"المتبقي هذا الشهر"}</div>
    <strong class="big">${sar(Math.abs(data.left))}</strong>
    ${salary?`<div class="meter"><i style="width:${Math.min(100,pct)}%"></i></div><small>استخدمت ${pct}% من دخلك شاملا الالتزامات</small>`:`<small>الدخل المسجل لهذا الشهر صفر</small>`}</div>
    ${lineChart()}</section>
    <div class="stats">${[["Banknote","الدخل الشهري",salary],["Landmark","الالتزامات",data.fixed],["ShoppingBag","المصروفات",data.spent]].map(([i,k,v])=>`<div class="stat"><span class="tile">${icon(i,22)}</span><div><small>${k}</small><strong>${sar(v)}</strong></div></div>`).join("")}</div>`;
}
function empty(msg,symbol="ReceiptText"){
  return `<div class="empty">${icon(symbol,32)}<p>${msg}</p></div>`;
}
function chart(values, mood=false){
  const entries=Object.entries(values), total=Object.values(values).reduce((a,b)=>a+b,0);
  if(!total)return empty(mood?"سجل شعورك عند إضافة مصروف لعرض التحليل.":"أضف مصروفك الأول ليظهر توزيع الإنفاق.","ChartPie");
  let p=0;
  const slices=entries.map(([,v],i)=>{
    const start=p;p+=v/total*100;
    return `${palette[i]} ${start}% ${p}%`;
  });
  return `<div class="chart"><div class="ring" style="background:conic-gradient(${slices.join(",")})"><div><strong>${amount(total)}</strong><small>ريال</small></div></div>
    <div class="legend">${entries.map(([name,v],i)=>`<div><i style="background:${palette[i]}"></i><span>${esc(name)}</span><b>${Math.round(v*100/total)}%</b></div>`).join("")}</div></div>`;
}
function rows(items,actions=false){
  return items.length ? items.map(t=>{
    const i=data.choices.indexOf(t.category);
    return `<div class="transaction"><span class="tile" style="background:${palette[i]}1a;color:${palette[i]}">${icon(symbols[i],20)}</span>
      <div><strong>${esc(t.title)}</strong><small>${t.category} · ${shortDate(t.date)}${t.mood?" · "+t.mood:""}</small></div>
      <span class="price">${sar(t.amount)}</span>${actions?`<button class="delete" data-do="delete:${t.id}" aria-label="حذف ${esc(t.title)}">${icon("Trash2",17)}</button>`:""}</div>`;
  }).join(""):empty("لا توجد مصروفات مسجلة لهذا الشهر.");
}
function followUp(){
  const recent=data.profile.tracking && data.items[0];
  const upcoming=data.catalog.filter(o=>o.start>data.today && o.net<=data.left).sort((a,b)=>a.start.localeCompare(b.start))[0];
  if(!recent&&!upcoming)return "";
  return `<div class="follow">
    ${recent?`<section class="box checkin"><div class="row"><h2>كيف كان شعورك وقت الشراء؟</h2></div>
      <p>${esc(recent.title)} · ${sar(recent.amount)} · ${shortDate(recent.date)}</p>
      <div class="emotion-list">${emotions.map((m,i)=>`<button type="button" aria-pressed="${recent.mood===m}" data-do="mood:${i}">${icon(moodIcons[i],19)} ${m}</button>`).join("")}</div></section>`:""}
    ${upcoming?`<section class="box occasion"><div class="row"><h2>${esc(upcoming.occasion)}</h2><span>${upcoming.example?"عرض تجريبي":"عرض قادم"}</span></div>
      <p>ابتداء من ${shortDate(upcoming.start)} · ${esc(upcoming.title)} بسعر ${sar(upcoming.net)}</p>
      ${button("تفاصيل العرض","upcoming:"+upcoming.id,"ArrowLeft","textbtn")}</section>`:""}
  </div>`;
}
function homePage(){
  return `${balance()}<div class="grid2 panels">
    <section class="box"><div class="row"><h2>توزيع المصروفات</h2>${button("التفاصيل","nav:insights","ArrowUpLeft","textbtn")}</div>
    ${chart(data.categories)}<div class="insight">${icon("Lightbulb",20)}<span>${esc(data.tips[0])}</span></div></section>
    <section class="box"><div class="row"><h2>آخر العمليات</h2>${button("عرض الكل","nav:expenses","ArrowLeft","textbtn")}</div>${rows(data.items.slice(0,4))}</section>
    </div>${followUp()}<div class="quick">${button("استيراد كشف","upload","FileUp","outline")}${attachment()}${button("تحليل ميزانيتي","nav:insights","ChartPie","outline")}</div>`;
}

function expensePage(){
  return `<section class="box"><div class="row"><h2>سجل المصروفات</h2>${button("استيراد كشف","upload","Upload","outline")}</div>
    <div class="filters"><input id="search" type="search" placeholder="ابحث في المصروفات" aria-label="بحث"><select id="category" aria-label="تصفية الفئة">${options(["كل الفئات",...data.choices])}</select></div>
    <div id="entries">${rows(data.items,true)}</div></section>`;
}
function filterRows(){
  const term=document.querySelector("#search").value.trim().toLowerCase();
  const cat=document.querySelector("#category").value;
  document.querySelector("#entries").innerHTML=rows(data.items.filter(t=>
    (cat==="كل الفئات"||t.category===cat)&&t.title.toLowerCase().includes(term)),true);
}
function addExpense(){
  const when=month===data.today.slice(0,7)?data.today:month+"-01";
  openModal("إضافة مصروف",`<form id="newExpense" class="stack">
    ${numeric("مبلغ المصروف","amount")}
    <label class="field">الفئة<select name="category">${options(data.choices)}</select></label>
    ${field("وصف المصروف","title","text","","placeholder='مثلا قهوة الصباح' maxlength=60")}
    ${field("تاريخ العملية","date","date",when,`max="${data.today}" required`)}
    <input type="hidden" name="reference" value="${crypto.randomUUID()}">
    ${data.profile.tracking?`<div><h3>كيف كان شعورك وقت الشراء؟ <small>اختياري</small></h3><div class="choice moods">
      ${emotions.map((m,i)=>`<label><input type="radio" name="mood" value="${m}"><span>${icon(moodIcons[i],19)} ${m}</span></label>`).join("")}</div></div>`:""}
    ${submit("حفظ المصروف","Check")}</form>`);
}
let statementFile, statementInfo, statementChoice;
function forgetStatement(){
  statementFile=statementInfo=statementChoice=null;
  importRows=[];
}
modal.addEventListener("close",()=>{if(!modal.open)forgetStatement();});
function upload(){
  forgetStatement();
  const template=encodeURIComponent("\uFEFFالتاريخ,الوصف,مدين,دائن,الفئة\r\n");
  openModal("استيراد كشف حساب",`<form class="stack statement" id="upload">
    <p>نزّل كشف الحساب من تطبيق البنك للفترة المطلوبة، ثم اختر الملف هنا. رفد لا يتصل بحسابك البنكي.</p>
    <label class="field">كشف بالريال السعودي<input name="file" type="file" accept=".pdf,.csv,.xlsx,.xls" required></label>
    <div class="stmt-help">
      <p><b>PDF</b> نقرأ جدول العمليات إذا أمكن تحديد النص. الصور والملفات المقفلة غير مدعومة.</p>
      <p><b>Excel أو CSV</b> اختر أعمدة التاريخ والمبلغ والوصف بنفسك. نقرأ الورقة الأولى في Excel.</p>
      <a class="link" href="data:text/csv;charset=utf-8,${template}" download="REFD-template.csv">${icon("Download",17)} تنزيل قالب CSV فارغ</a>
    </div>
    <label class="checkrow"><input type="checkbox" required name="sarOnly">المبالغ في الكشف بالريال السعودي.</label>
    <p class="hint">حتى 2 ميجابايت و1000 عملية و50 صفحة PDF. يُرسل الكشف إلى خادم رفد لقراءته. لا نحفظ الملف، وتختار المصروفات قبل إضافتها.</p>
    ${submit("قراءة الكشف","FileText")}</form>`);
}
function mapStatement(){
  const {source,header,headers,forbidden,samples,count}=statementInfo;
  const pdf=source==="pdf", v=statementChoice;
  const col=(name,label,required=false)=>`<label class="field">${label}
    <select name="${name}" ${required?"required":""}>
      <option value="">${required?"اختر العمود":"بدون"}</option>
      ${headers.map((h,i)=>`<option value="${i}" ${String(v[name])===String(i)?"selected":""} ${name==="amount"&&forbidden.includes(i)?"disabled":""}>${i+1} · ${esc(h)}</option>`).join("")}
    </select><small data-sample="${name}"></small></label>`;
  const mode=(key,label)=>`<option value="${key}" ${v.mode===key?"selected":""}>${label}</option>`;
  openModal("كيف يظهر المصروف في كشفك؟",`<form id="mapStatement" class="stack statement">
    <div class="stmt-file"><bdi>${esc(statementFile.name)}</bdi>${button("تغيير الملف","upload",null,"link")}</div>
    ${pdf?`<p class="hint">استخرجنا ${count} حركة. قارن الأمثلة بالكشف قبل المتابعة.</p>`:`<div class="stmt-header"><label>صف عناوين الأعمدة <input aria-label="رقم صف العناوين" type="number" name="header" min="1" max="50" value="${header}" required></label>
       <button type="button" data-do="readHeader" class="link">قراءة هذا الصف</button></div>`}
    <div class="grid2">${col("date","تاريخ العملية",true)}${col("amount","مبلغ العملية",true)}</div>
    <label class="field">كيف تميّز المبالغ الخارجة؟
      <select name="mode" required>
        <option value="">اختر حسب كشفك</option>
        ${mode("debit","عمود مستقل للمدين أو السحب فقط")}
        ${mode("negative","المصروف بالسالب مثل ‎−50، والإيداع بالموجب")}
        ${mode("positive","المصروف بالموجب مثل ‎+50، والإيداع بالسالب")}
        ${mode("type","عمود آخر يحدد مدين أو دائن")}
      </select></label>
    <div id="stmtDirection">${col("direction","عمود مدين أو دائن",true)}</div>
    <div class="grid2">${col("description","وصف العملية") }${pdf?"":col("category","الفئة إن وجدت")}
    <label class="field" id="stmtOrder">ترتيب التاريخ<select name="order">
      <option value="dmy">اليوم ثم الشهر ثم السنة</option>
      <option value="mdy" ${v.order==="mdy"?"selected":""}>الشهر ثم اليوم ثم السنة</option>
    </select></label></div>
    <p class="hint" id="stmtHint"></p>
    ${submit("عرض المصروفات")}</form>`);
  updateMapping();
}
function updateMapping(){
  const form=document.getElementById("mapStatement"), f=form.elements, info=statementInfo;
  const typed=f.mode.value==="type";
  form.querySelector("#stmtDirection").hidden=!typed;
  f.direction.disabled=!typed;
  form.querySelectorAll("[data-sample]").forEach(el=>{
    const index=f[el.dataset.sample].value, values=info.samples.map(row=>row[index]).filter(Boolean);
    el.textContent=values.length?"من كشفك  "+values.join("  ·  "):"";
  });
  const first=info.samples[0][f.date.value]||"";
  form.querySelector("#stmtOrder").hidden=/^\d{4}[-/]/.test(digits(first));
  form.querySelector("#stmtHint").textContent=f.mode.value==="debit"?
    "تأكد أن هذا العمود لا يشمل الإيداعات. نأخذ قيمة كل مبلغ فيه حتى لو كُتب بالسالب.":
    "لا تختَر الرصيد. إذا كان المبلغ يشمل السحب والإيداع، حدّد إشارة المصروف أو عمود مدين ودائن.";
}
async function readStatement(form, mapping={}){
  const file=statementFile, body=new FormData();
  body.append("file",file);
  body.append("mapping",JSON.stringify(mapping));
  const result=await request("preview",body);
  if(!form.isConnected || !modal.open || file!==statementFile)return;
  if(result.rows)return preview(result);
  statementInfo=result;
  statementChoice=result.defaults;
  mapStatement();
}
function preview({rows,excluded,future=0,summaries=0}){
  importRows=rows;
  openModal("راجع المصروفات",`<form id="confirm" class="stack statement">
    <div class="stmt-file"><strong>${rows.length} مصروف</strong>${button("مراجعة الأعمدة","remap",null,"link")}</div>
    ${excluded?`<p class="hint">استبعدنا ${excluded-future-summaries} من الإيداعات أو القيم الصفرية${summaries?` و${summaries} من صفوف الإجمالي أو الرصيد`:""}.${future?` لم نضف ${future} بتاريخ مستقبلي. راجع ترتيب التاريخ.`:""}</p>`:""}
    <p>حدّد ما صرفته فقط. استبعد التحويلات بين حساباتك وأي مبلغ حسبته ضمن التزامات الشهر.</p>
    <div class="stmt-file"><label class="checkrow"><input type="checkbox" id="stmtAll">تحديد الكل</label>
      <strong aria-live="polite" id="stmtTotal"></strong></div>
    <div class="stmt-list">${rows.map((item,i)=>`<div class="importrow">
      <label class="checkrow"><input name="keep${i}" type="checkbox"><span><bdi>${esc(item.title)}</bdi><small>${esc(item.date)}</small></span><strong>${sar(halalas(item.amount))}</strong></label>
      <select name="cat${i}" aria-label="فئة العملية ${i+1}">${options(data.choices,item.category)}</select>
    </div>`).join("")}</div>
    <p class="hint">يمكنك تعديل الفئة. إذا استوردت نفس الكشف مرة أخرى يتجاهل رفد العمليات المطابقة.</p>
    ${submit("إضافة المصروفات المحددة","Check")}</form>`);
  updateTotal();
}
function updateTotal(){
  const form=document.getElementById("confirm");
  let n=0,total=0;
  for(const field of form.querySelectorAll("input[name^=keep]:checked")){
    n++;total+=halalas(importRows[Number(field.name.slice(4))].amount);
  }
  const all=form.querySelector("#stmtAll");
  all.checked=n===importRows.length;
  all.indeterminate=n>0&&!all.checked;
  form.querySelector("#stmtTotal").textContent=`المحدد ${n} من ${importRows.length}  ·  ${amount(total)} ر.س`;
  form.querySelector("button[type=submit]").disabled=!n;
}
modal.addEventListener("change",e=>{
  if(e.target.closest("#mapStatement"))updateMapping();
  if(e.target.closest("#confirm")){
    if(e.target.id==="stmtAll")modal.querySelectorAll("input[name^=keep]").forEach(el=>el.checked=e.target.checked);
    updateTotal();
  }
});

function confirmAdvice(){
  const top=Object.keys(data.categories)[0];
  const rows=[["الدخل",data.plan.salary],["الالتزامات",data.fixed],["المصروفات",data.spent],["المتبقي",data.left]];
  if(top)rows.push(["أكبر فئة إنفاق · "+top,data.categories[top]]);
  openModal("تحديث توصيات "+monthName(month),`
    <form id="advice">
      <p>سيرسل رفد إجاباتك السبع ونتيجة التحليل مع هذا الملخص إلى Nemotron عبر OpenRouter لهذه المرة فقط.</p>
      <div class="advice-preview">${rows.map(([label,value])=>`<div class="row detail"><span>${esc(label)}</span><strong>${sar(value)}</strong></div>`).join("")}</div>
      <p class="hint">لن يرسل رفد اسمك أو تفاصيل العمليات الفردية.</p>
      <div class="tools">${submit("أوافق على الإرسال","Sparkles")}${button("إلغاء","close","","outline")}</div>
    </form>`);
}
function insightsPage(){
  const result=data.result;
  const links=result?`<section class="box"><h2>قراءة في عاداتك</h2>
    <p>${result.spending?"تشير إجاباتك إلى احتمال تكرار صعوبة تغطية مصاريفك آخر الشهر.":"تشير إجاباتك إلى أن صعوبة تغطية مصاريفك آخر الشهر قد تكون أقل تكرارا."}</p>
    <p>تأثير المزاج في الشراء ${result.mood_level} لدى المجموعة الأقرب إلى إجاباتك.</p>
    <small>يعتمد هذا التقدير على إجاباتك السلوكية السبع.</small></section>`:"";
  return `<div class="stack"><div class="grid2 panels"><section class="box"><h2>مصروفاتك حسب الفئة</h2>
    ${chart(data.categories)}
    ${Object.entries(data.categories).map(([k,v])=>`<div class="row detail"><span>${k}</span><strong>${sar(v)}</strong></div>`).join("")}</section>
    <section class="box"><h2>ميزانيتك الشهرية</h2>${Object.entries(fixedNames).map(([k,n])=>`<div class="row detail"><span>${n}</span><strong>${sar(data.plan[k])}</strong></div>`).join("")}
    <div class="row detail"><span>الصرف اليومي</span><strong>${sar(data.spent)}</strong></div>
    <div class="total"><span>المتبقي</span><strong>${sar(data.left)}</strong></div>
    ${data.plan.salary?`<p class="hint">يمثل المتبقي ${Math.round(data.left/data.plan.salary*100)}% من دخلك الشهري.</p>`:""}</section></div>
    ${result?`<div class="grid2 panels"><section class="box"><h2>المصروفات حسب الشعور</h2>${chart(data.moods,true)}<small>من واقع ${data.marked} عملية سجلت فيها شعورك هذا الشهر.</small></section>${links}</div>`:""}
    <section class="box" id="adviceCard"><div class="row advice-head"><div><h2>توصياتك</h2>
      <small>${result?(result.recommendations.source==="live_nemotron"?"توصيات من Nemotron":"توصيات محفوظة"):"ميزانيتك ونصائح محفوظة"}</small></div>
      ${result?button("تحديث التوصيات","advice","Sparkles","outline"):""}</div>
      ${data.advice_stale?'<p class="hint">تغيرت أرقام الشهر. حدث التوصيات لتشمل التغييرات.</p>':""}
    ${data.tips.map(t=>`<div class="tip">${icon("Lightbulb",20)}<span>${esc(t)}</span></div>`).join("")}</section></div>`;
}
function offersPage(){
  const active = data.catalog.filter(o=>o.active);
  return `<section class="box"><div class="row"><h2>عروض المناسبات</h2></div>
    <p class="hint">نعرض ما يناسب المبلغ الذي تحدده ضمن المتبقي من ميزانيتك الحالية. الأسعار بالريال بعد الخصم.</p>
    <div class="grid2">${numeric("ميزانية الشراء","limit",Math.max(0,data.left)/100)}
    <label class="field">الفترة<select id="scope"><option value="active">العروض المتاحة اليوم</option><option value="future">المناسبات القادمة</option><option value="examples">كل الأمثلة بما فيها المنتهية</option></select></label></div>
    <div id="deals">${offerCards(active,Math.max(0,data.left))}</div></section>`;
}
function offerCards(offers,limit){
  const eligible=offers.filter(o=>o.net<=Math.min(limit,Math.max(0,data.left)));
  if(!eligible.length) return empty(offers.length?"لا يوجد عرض ضمن الميزانية المحددة.":"لا توجد عروض سارية اليوم. يمكنك معاينة العروض التجريبية من قائمة الفترة.","Tag");
  return `<div class="grid2 coupons">${eligible.map(o=>`<article class="deal">
    <div class="row"><small>${esc(o.occasion)}${o.example?" · تجريبي":""}</small><span class="tagged">${o.active?"ساري":o.start>data.today?"قادم":"منتهي"}</span></div>
    <div class="ticket"><div class="percent">${o.discount}%<small>خصم</small></div><div><h2>${esc(o.title)}</h2><strong>${sar(o.net)} <del>${amount(o.price)}</del></strong></div></div>
    <div class="row code"><bdi>${esc(o.code)}</bdi>${button("نسخ","copy:"+o.code,"Copy","textbtn")}</div><small>${shortDate(o.start)} – ${shortDate(o.end)} ${o.end.slice(0,4)}</small></article>`).join("")}</div>`;
}
function updateDeals(){
  const scope=document.querySelector("#scope").value;
  const limit=inputValue(document.querySelector("[name=limit]"),true);
  if(limit===null){document.querySelector("#deals").innerHTML="";return;}
  document.querySelector("#deals").innerHTML=offerCards(data.catalog.filter(o=>scope==="active"?o.active:scope==="future"?o.start>data.today:o.example),limit);
}
function settingsPage(){
  const note=!data.demo?"":window.refdBridge&&!window.refdDemoResumable?.()
    ?"تخزين التبويب غير متاح. قد تنتهي التجربة عند تحديث الصفحة."
    :"تبقى تعديلاتك المحفوظة عند تحديث هذا التبويب. تنتهي التجربة عند تسجيل الخروج أو بعد 12 ساعة من بدئها.";
  return `<div class="settings"><div class="box userbox"><div class="row"><strong>${esc(data.name)}</strong>${button("تسجيل الخروج","logout","LogOut","outline")}</div>${note?`<p class="hint">${note}</p>`:""}</div>${profileForm()}</div>`;
}
// Admin pages share the site's signed-in session. Only the current view and filters live here.
const adminTabs = {
  overview:["نظرة عامة","House"], catalog:["إدارة العروض","TicketPercent"],
  settings:["الإعدادات","Settings"], history:["سجل الأنشطة","Clock3"]
};
let adminTab="overview", offerQuery="", offerScope="all", adminUnavailable=false;
const adminDate=(value,options)=>new Date(value).toLocaleString("ar-EG-u-nu-latn",{
  timeZone:"Asia/Riyadh", ...options
});
const adminTime=value=>adminDate(value,{hour:"numeric",minute:"2-digit"});
function adminDay(value){
  return adminDate(value+"T12:00:00Z",{day:"numeric",month:"short",year:"numeric"});
}
function adminSide(){
  return Object.entries(adminTabs).map(([id,[text,sym]])=>
    `<button class="navitem ${adminTab===id?"current":""}" data-do="manage:${id}"
      ${adminTab===id?'aria-current="page"':""}>${icon(sym,20)}<span>${text}</span></button>`).join("");
}
function adminShell(){
  return `<div class="ad-shell"><div class="ad-side">
      <div class="ad-brand">${brand()}<span>لوحة الإدارة</span></div>
      <nav aria-label="أقسام الإدارة">${adminSide()}</nav>
      <div class="ad-foot">${button("تسجيل الخروج","logout","LogOut","outline")}</div>
    </div><div class="ad-main">${adminPage()}</div></div>`;
}
function adminPage(){
  const view={overview:adminOverview,catalog:adminCatalog,settings:adminSettings,history:()=>activityList(false)};
  const day=adminDate(data.today+"T12:00:00Z",{weekday:"long",day:"numeric",month:"long",year:"numeric"});
  return `<section class="ad-body">
    ${!data.adminPortal?`<div class="ad-inline">${adminSide()}</div>`:""}
    <div class="ad-header"><div><h1>${adminTabs[adminTab][0]}</h1>
      <div class="ad-date">${icon("CalendarDays",16)}${day}</div></div>
      ${["overview","catalog"].includes(adminTab)?button("إضافة عرض","newOffer","Plus"):adminTab==="history"?button("تحديث السجل","adminRefresh","Clock3","outline"):""}
    </div>${view[adminTab]()}</section>`;
}
function adminOverview(){
  const live=data.catalog.filter(o=>o.active).length;
  return `<div class="ad-stats">
    <button class="ad-stat ad-feature" data-do="manage:catalog">
      <span>${icon("TicketPercent")}العروض المتاحة اليوم</span>
      <b>${live}</b><small>كل العروض (${data.catalog.length}) ${icon("ChevronLeft",15)}</small>
    </button>
    <div class="ad-stat"><span>${icon("UserRound")}عدد المستخدمين</span>
      <b>${Number.isInteger(data.accounts)&&!adminUnavailable?data.accounts:"العدد غير متاح"}</b>
      <small>بدون حسابات الإدارة والتجربة</small></div>
  </div>
  <div class="ad-layout"><div class="ad-panel ad-offers">
    <div class="ad-heading"><h2>العروض</h2>${button("كل العروض","manage:catalog","ChevronLeft","textbtn")}</div>
    ${offerList(true)}
  </div>${activityList(true)}</div>
  <div id="ad-health" class="ad-panel" aria-live="polite">${healthPanel()}</div>`;
}
function healthPanel(){
  const checked=data.checkedAt&&Array.isArray(data.tables);
  const last=checked?"آخر فحص ناجح "+adminTime(data.checkedAt)+" بتوقيت الرياض":"لم يكتمل الفحص";
  return `<div><h2>حالة النظام</h2><small>${last}</small></div>
    ${adminUnavailable||!checked?'<span class="ad-offline">تعذّر التحقق من الاتصال. حاول مرة أخرى.</span>':
      `<span class="ad-online">${icon("CircleCheck",18)}الخادم يستجيب</span>
       <span class="ad-online">${icon("CircleCheck",18)}قاعدة البيانات متصلة</span>`}
    <div class="tools">${checked&&!adminUnavailable?button("جداول قاعدة البيانات","adminTables","Layers","outline"):""}
    ${button("فحص الآن","adminRefresh","HeartPulse","outline")}</div>`;
}
function adminTables(){
  const labels={users:"كل الحسابات",sessions:"جلسات الدخول",plans:"الخطط الشهرية",expenses:"المصروفات",
    ai_insights:"التحليل السلوكي",occasions:"المناسبات",offers:"العروض",settings:"الإعدادات",audit:"سجل الأنشطة"};
  openModal("جداول قاعدة البيانات",`<p class="ad-hint">يعرض الجدول الأعداد فقط. يشمل عدد الحسابات حسابات الإدارة والتجربة.</p>
    <table class="ad-tables"><thead><tr><th>الجدول</th><th>الاسم في SQLite</th><th>السجلات</th></tr></thead>
    <tbody>${data.tables.map(t=>`<tr><td>${esc(labels[t.name])}</td><td><bdi>${esc(t.name)}</bdi></td><td>${t.count}</td></tr>`).join("")}</tbody></table>`);
}
async function adminRefresh(){
  const region=document.getElementById("ad-health");
  if(region)region.innerHTML='<span role="status">جارٍ فحص الاتصال بالخادم وقاعدة البيانات…</span>';
  try{
    await refresh();
    if(data.admin)showToast(adminTab==="history"?"تم تحديث السجل":"تم تحديث حالة النظام");
  }catch(error){
    adminUnavailable=true;
    if(region?.isConnected&&document.querySelector(".ad-body"))render();
    throw error;
  }
}
function offerState(o){return o.active?"live":o.start>data.today?"future":"ended";}
const offerLabels={live:"متاح",future:"قادم",ended:"انتهى"};
function adminCatalog(){
  return `<div class="ad-panel ad-offers"><div class="ad-find">
    <label>${icon("Search",19)}<input id="ad-search" type="search" aria-label="بحث في العروض" placeholder="ابحث باسم المنتج أو المناسبة أو الرمز" value="${esc(offerQuery)}"></label>
    <select id="ad-filter" aria-label="حالة العرض">${Object.entries({all:"كل العروض",...offerLabels}).map(([id,v])=>
      `<option value="${id}" ${offerScope===id?"selected":""}>${v}</option>`).join("")}</select>
  </div><div id="ad-results">${offerList(false)}</div></div>`;
}
function offerList(short){
  const order={live:0,future:1,ended:2};
  const offerings=data.catalog.filter(o=>short||((offerScope==="all"||offerState(o)===offerScope)&&
    [o.title,o.occasion,o.code].some(x=>x.toLowerCase().includes(offerQuery.trim().toLowerCase()))))
    .sort((a,b)=>order[offerState(a)]-order[offerState(b)]||
      (offerState(a)==="ended"?b.end.localeCompare(a.end):a.start.localeCompare(b.start)));
  if(!offerings.length)return `<p class="ad-empty">${data.catalog.length?"لا توجد عروض مطابقة. جرّب اسمًا آخر أو غيّر حالة العرض.":"لا توجد عروض. اضغط «إضافة عرض» لإنشاء أول عرض."}</p>`;
  return `<div class="ad-list ${short?"ad-short":"ad-full"}">
    <div class="ad-cols"><span>المنتج والرمز</span>${short?"":"<span>المناسبة وفترة العرض</span>"}<span>بعد الخصم</span><span>الحالة</span><span></span></div>
    ${offerings.slice(0,short?4:undefined).map(o=>{
      const status=offerState(o);
      const sym=/دراس|كتاب|مدرس/.test(o.title)?"GraduationCap":/منزل/.test(o.title)?"House":/سلة|غذا/.test(o.title)?"ShoppingCart":/سماع|إلكترون/.test(o.title)?"Smartphone":"Gift";
      return `<div class="ad-line"><div class="ad-item"><span class="ad-symbol" data-kind="${sym}">${icon(sym,20)}</span>
        <div><strong>${esc(o.title)}${o.example?" <small>· تجريبي</small>":""}</strong><bdi dir="ltr">${esc(o.code)}</bdi></div></div>
        ${short?"":`<div class="ad-period">${esc(o.occasion)}<small>${adminDay(o.start)} – ${adminDay(o.end)}</small></div>`}
        <div class="ad-price"><strong>${sar(o.net)}</strong><small>خصم <bdi dir="ltr">${o.discount}%</bdi></small></div>
        <span class="ad-state ${status}">${offerLabels[status]}</span>
        <div class="ad-actions"><button data-do="editOffer:${o.id}" aria-label="تعديل ${esc(o.title)}">${icon("Pencil",16)}تعديل</button>
          ${short?"":`<button data-do="removeOffer:${o.id}" aria-label="حذف ${esc(o.title)}">${icon("Trash2",16)}حذف</button>`}</div>
      </div>`;
    }).join("")}</div>`;
}
function editOffer(id){
  const o=id?data.catalog.find(row=>row.id===Number(id)):null;
  if(id&&!o)throw new Error("لم يعد العرض موجودًا. حدّث الصفحة.");
  const start=o?.start||data.today;
  openModal(o?"تعديل العرض":"إضافة عرض",`<form id="offer">
    ${o?`<input type="hidden" name="offerId" value="${o.id}">`:""}
    ${field("اسم المنتج","title","text",o?.title,"required maxlength=80 placeholder='مثال، سلة غذائية'")}
    <div class="grid2">
      ${field("المناسبة","occasion","text",o?.occasion,"required maxlength=80 placeholder='مثال، اليوم الوطني'")}
      ${field("رمز الخصم","code","text",o?.code,"required dir=ltr maxlength=30 placeholder='SAVE10'")}
      ${numeric("السعر قبل الخصم","price",o?(o.price/100).toFixed(2):"")}
      ${field("نسبة الخصم (%)","discount","number",o?.discount,"required min=1 max=100 step=1 placeholder=10")}
      ${field("بداية العرض","start","date",start,"required")}
      ${field("آخر يوم للعرض","end","date",o?.end||start,"required")}
    </div>
    <div class="ad-net"><span>السعر بعد الخصم</span><strong id="ad-net-value" aria-live="polite"></strong></div>
    <div class="ad-save">${submit(o?"حفظ التعديلات":"حفظ العرض","Check")}${button("إلغاء","close",null,"outline")}</div>
  </form>`);
  updateNet(modal.querySelector("form"));
}
function updateNet(form){
  const {price,discount,start,end,code}=form.elements;
  const value=halalas(price.value), pct=discount.valueAsNumber;
  code.setCustomValidity(code.value&&!/^[a-zA-Z0-9_-]+$/.test(code.value.trim())?"استخدم حروفًا إنجليزية أو أرقامًا أو الرمزين - و _ فقط.":"");
  end.setCustomValidity(start.value>end.value&&end.value?"اختر تاريخ انتهاء يوافق بداية العرض أو يأتي بعدها.":"");
  form.querySelector("#ad-net-value").innerHTML=value>0&&Number.isInteger(pct)&&pct>=1&&pct<=100?
    sar(Math.round(value*(100-pct)/100)):"—";
}
let preference="accounts", accountQuery="", accountPage=1, accountList=[], accountRequest=0;
function clearAccounts(){
  ++accountRequest;
  accountList=[];
  accountQuery="";
  accountPage=1;
}
function adminSettings(){
  if(!data.localAccounts)return alertForm();
  const tabs=[["accounts","UserRound","الحسابات المسجلة"],["alerts","BellRing","تنبيهات الصرف"]];
  return `<div class="ad-prefs" role="group" aria-label="أقسام الإعدادات">
    ${tabs.map(([id,symbol,title])=>`<button data-do="prefs:${id}" aria-pressed="${preference===id}">
       ${icon(symbol,18)}${title}</button>`).join("")}
  </div>${preference==="alerts"?alertForm():`<section class="ad-panel ad-accounts">
    <div class="account-title"><h2>إدارة الحسابات</h2>
      <label class="account-search">${icon("Search",18)}
      <input id="accountSearch" type="search" aria-label="بحث بالاسم أو البريد الإلكتروني" maxlength="100"
        placeholder="الاسم أو البريد الإلكتروني" value="${esc(accountQuery)}" autocomplete="off"></label>
    </div>
    <div id="account-list" aria-live="polite"></div>
  </section>`}`;
}
async function readAccounts(){
  const panel=document.getElementById("account-list");
  if(!panel||!data?.admin||!data.localAccounts)return;
  const current=++accountRequest;
  accountList=[];
  panel.innerHTML='<p class="ad-hint" role="status">جارٍ تحميل الحسابات…</p>';
  try{
    const result=await request("admin",{task:"accounts",q:accountQuery.trim(),page:accountPage});
    if(!panel.isConnected||current!==accountRequest)return;
    if(!Array.isArray(result.users))throw new Error("تعذر تحميل الحسابات.");
    if(!result.users.length&&accountPage>1){
      accountPage=Math.max(1,accountPage-1);
      return readAccounts();
    }
    accountPage=result.page;
    accountList=result.users;
    if(!accountList.length){
      panel.innerHTML=empty(accountQuery.trim()?"لا يوجد حساب يطابق البحث.":"لا توجد حسابات مسجلة حتى الآن.","UserRound");
      return;
    }
    panel.innerHTML=`<div class="account-grid account-labels"><span>الاسم والبريد الإلكتروني</span><span>الحالة</span><span>الإجراءات</span></div>
    ${accountList.map(u=>`<div class="account-grid account-record">
      <div class="account-identity"><i>${icon("UserRound",21)}</i><div><strong><bdi>${esc(u.name)}</bdi></strong>
        <bdi dir="ltr">${esc(u.email)}</bdi></div></div>
      <span class="ad-state ${u.is_active?"live":"ended"}">${u.is_active?"نشط":"معطّل"}</span>
      <div class="account-controls">
        <button data-do="${u.is_active?"disable":"enable"}:${u.id}" aria-label="${u.is_active?"تعطيل":"تفعيل"} حساب ${esc(u.name)}">${icon(u.is_active?"LockKeyhole":"CircleCheck",16)}${u.is_active?"تعطيل":"تفعيل"}</button>
        <button data-do="deleteAccount:${u.id}" aria-label="حذف حساب ${esc(u.name)}">${icon("Trash2",16)}حذف</button>
      </div></div>`).join("")}
      ${result.pages>1?`<div class="account-paging">
        <button data-do="accountPage:${accountPage-1}" ${accountPage<=1?"disabled":""}>السابق</button>
        <span>صفحة ${accountPage} من ${result.pages}</span>
        <button data-do="accountPage:${accountPage+1}" ${accountPage>=result.pages?"disabled":""}>التالي</button>
      </div>`:""}`;
  }catch(err){
    if(panel.isConnected&&current===accountRequest)
      panel.innerHTML=`<p class="error">${esc(errorText(err))}</p>${button("إعادة المحاولة","retryAccounts",null,"outline")}`;
  }
}
function confirmAccount(task,id){
  const user=accountList.find(u=>String(u.id)===id);
  if(!user||!data.admin||!data.localAccounts)return;
  const [title,message,label]={
    disable:["تعطيل الحساب؟","سيخرج المستخدم من جميع الجلسات ولن يستطيع تسجيل الدخول حتى تعيد تفعيل حسابه. ستبقى بياناته محفوظة.","تأكيد التعطيل"],
    enable:["تفعيل الحساب؟","سيتمكن المستخدم من تسجيل الدخول مجددًا بكلمة مروره الحالية.","تأكيد التفعيل"],
    deleteAccount:["حذف الحساب نهائيًا؟","سيُحذف الحساب وجميع خططه ومصروفاته وتحليلاته. لا يمكن التراجع عن الحذف.","حذف الحساب نهائيًا"]
  }[task];
  const remove=task==="deleteAccount";
  openModal(title,`<form class="stack" id="accountAction" data-task="${task}" data-id="${id}">
    <div class="account-selected"><strong><bdi>${esc(user.name)}</bdi></strong><bdi dir="ltr">${esc(user.email)}</bdi></div>
    <p>${message}</p>
    ${remove?'<label class="checkrow"><input type="checkbox" id="deleteAck" required>أؤكد حذف هذا الحساب وبياناته نهائيًا.</label>':""}
    <p role="alert" class="error" hidden></p>
    <div class="account-confirm">${button("إلغاء","close",null,"outline")}
      <button type="submit" class="btn ${remove?"account-danger":"primary"}">${label}</button></div></form>`);
  const form=document.getElementById("accountAction");
  form.accountEmail=user.email;
  form.querySelector("[data-do=close]").focus();
}
let accountTimer;
document.addEventListener("input",event=>{
  const input=event.target;
  if(input.id!=="accountSearch")return;
  clearTimeout(accountTimer);
  accountQuery=input.value;accountPage=1;accountList=[];++accountRequest;
  document.getElementById("account-list").replaceChildren();
  accountTimer=setTimeout(()=>{if(input.isConnected)readAccounts();},220);
});
function alertForm(){
  return `<div class="ad-alerts"><form class="ad-panel" id="threshold">
    <h2>تنبيهات الصرف</h2>
    <p>يظهر التنبيه في الرئيسية والمصروفات عندما تبلغ المصروفات المسجلة النسبة المحددة من المتاح بعد الالتزامات.</p>
    ${field("نسبة التنبيه لجميع المستخدمين (%)","threshold","number",data.threshold,"required min=1 max=100 step=1")}
    <div class="ad-presets">${[60,70,80,90,100].map(n=>`<button type="button" dir="ltr" data-do="setLimit:${n}" aria-pressed="${data.threshold===n}">${n}%</button>`).join("")}</div>
    <small class="ad-saved">النسبة المحفوظة الآن <bdi dir="ltr">${data.threshold}%</bdi></small>
    ${submit("حفظ نسبة التنبيه","Check")}
    </form><div class="ad-panel"><h2>ما الذي يراه المستخدم؟</h2>
      <div id="ad-example" aria-live="polite">${thresholdExample(data.threshold)}</div>
    </div></div>`;
}
function thresholdExample(value){
  if(!Number.isInteger(value)||value<1||value>100)return '<p class="error">اختر عددًا صحيحًا من 1 إلى 100.</p>';
  return `<div class="ad-meter"><i style="width:${value}%"></i></div>
    <div class="warning">${icon("BellRing",19)}<span>استهلكت <bdi dir="ltr">${value}%</bdi> من المتاح بعد الالتزامات.</span></div>
    <small>المتاح للصرف = دخل الشهر − الالتزامات الشهرية</small>`;
}
function previewLimit(form){
  const value=form.elements.threshold.valueAsNumber;
  document.getElementById("ad-example").innerHTML=thresholdExample(value);
  form.querySelectorAll("[data-do]").forEach(el=>el.setAttribute("aria-pressed",el.dataset.do==="setLimit:"+value));
}
function activityRows(rows){
  return rows.map(r=>{
    const when=r.stamp.replace(" ","T")+"Z";
    const time=adminDate(when,{day:"numeric",month:"short",year:"numeric",hour:"numeric",minute:"2-digit"});
    const sym=/عرض/.test(r.action)?"Tag":/تنبيه|إعداد/.test(r.action)?"Bell":/دخول|خروج/.test(r.action)?"UserRound":"ReceiptText";
    return `<div class="ad-event"><i>${icon(sym,17)}</i><div><b>${esc(r.action)}</b><time datetime="${esc(when)}">${time}</time></div></div>`;
  }).join("");
}
function activityList(short){
  return `<div class="ad-panel ad-history">
    <div class="ad-heading"><h2>${short?"آخر الأنشطة":"الأنشطة حسب الوقت"}</h2>
    ${short?button("السجل الكامل","manage:history","ChevronLeft","textbtn"):"<small>بتوقيت الرياض</small>"}</div>
    <div id="ad-events">${data.audit.length?activityRows(short?data.audit.slice(0,4):data.audit):'<p class="ad-empty">لا توجد أنشطة مسجّلة حتى الآن.</p>'}</div>
    ${!short&&data.hasMore?button("عرض أنشطة أقدم","olderEvents","ChevronDown","outline"):""}
  </div>`;
}
async function olderEvents(control){
  const events=data.audit, before=events.at(-1).id;
  const reply=await request("admin",{task:"activity",before});
  if(!control.isConnected)return;
  events.push(...reply.audit);
  data.hasMore=reply.hasMore;
  document.getElementById("ad-events").insertAdjacentHTML("beforeend",activityRows(reply.audit));
  if(!reply.hasMore)control.remove();
}
async function navigate(target){
  if(target==="offers"||target==="settings"){
    month=data.today.slice(0,7);
    data=await request("state?month="+month);
  }
  page=target;
  render();
  app.scrollTop=0;
}
async function action(control){
  const [name,arg]=control.dataset.do.split(":");
  switch(name){
    case "register": case "login":loginMode=name;signIn();return;
    case "password":{
      const input=control.previousElementSibling;
      input.type=input.type==="password"?"text":"password";
      control.innerHTML=icon(input.type==="text"?"EyeOff":"Eye",19);
      control.setAttribute("aria-label",(input.type==="text"?"إخفاء ":"إظهار ")+(input.id==="pw-confirm"?"تأكيد كلمة المرور":"كلمة المرور"));return;
    }
    case "demo":case "budgetdemo":{
      const old=control.innerHTML;
      control.textContent="جار فتح الحساب…";
      try{await request("demo",{financialOnly:name==="budgetdemo"});month="";page="home";}
      finally{control.innerHTML=old;}
      break;
    }
    case "remap":return mapStatement();
    case "readHeader":{
      const form=control.form;
      if(!form.elements.header.reportValidity())return;
      const error=form.querySelector(".error");
      error.hidden=true;
      try{await readStatement(form,{header:form.elements.header.value});}
      catch(err){error.textContent=errorText(err);error.hidden=false;}
      return;
    }
    case "logout":
      await request("logout",{});
      month="";page="home";loginMode="login";toast.hidden=true;importRows=[];modal.replaceChildren();
      if(data?.adminPortal){
        data={adminPortal:true,signedIn:false};
        adminTab="overview";offerScope="all";offerQuery="";adminUnavailable=false;
        return adminSignIn();
      }
      break;
    case "nav":return navigate(arg);
    case "close":modal.close();return;
    case "add":return addExpense();
    case "upload":return upload();
    case "pdf":{
      const old=control.innerHTML;
      control.textContent="جار إعداد التقرير…";
      try{await downloadReport();}finally{control.innerHTML=old;}
      return;
    }
    case "advice":return confirmAdvice();
    case "mood":{
      const item=data.items[0], mood=emotions[Number(arg)];
      await request("mood",{id:item.id,mood:item.mood===mood?null:mood});
      break;
    }
    case "upcoming":{
      const offer=data.catalog.find(o=>o.id===Number(arg));
      openModal(offer.occasion,offerCards([offer],data.left));return;
    }
    case "next": case "prev":{
      const date = new Date(month+"-01T00:00:00Z");
      date.setUTCMonth(date.getUTCMonth()+(name==="prev"?-1:1));
      month=date.toISOString().slice(0,7);break;
    }
    case "manage":
      clearAccounts();preference="accounts";
      adminTab=arg;
      offerQuery="";offerScope="all";
      render();app.scrollTop=0;return;
    case "prefs":
      if(!data.admin || !data.localAccounts || preference===arg)return;
      clearAccounts();preference=arg;render();return;
    case "accountPage":accountPage=Number(arg);return readAccounts();
    case "retryAccounts":return readAccounts();
    case "enable":case "disable":case "deleteAccount":return confirmAccount(name,arg);
    case "adminTables":return adminTables();
    case "adminRefresh":return adminRefresh();
    case "olderEvents":return olderEvents(control);
    case "newOffer":return editOffer();
    case "editOffer":return editOffer(arg);
    case "setLimit":{
      const form=control.form;
      form.elements.threshold.value=arg;
      previewLimit(form);return;
    }
    case "removeOffer":{
      const offer=data.catalog.find(o=>o.id===Number(arg));
      if(!offer)return;
      openModal("حذف العرض",`<p>هل تريد حذف عرض «${esc(offer.title)}» بالرمز <bdi>${esc(offer.code)}</bdi>؟</p>
        <form id="removeOffer"><input type="hidden" name="offerId" value="${offer.id}">
        <div class="ad-save"><p class="error" role="alert" hidden></p>
        <button class="btn danger" type="submit">حذف العرض</button>${button("إلغاء","close",null,"outline")}</div></form>`);return;
    }
    case "delete":
      openModal("تأكيد الحذف",`<p>هل تريد حذف هذا المصروف من السجل؟</p><div class="tools">${button("حذف","remove:"+arg,"Trash2","danger")}${button("إلغاء","close","","outline")}</div>`);return;
    case "remove":await request("remove",{id:arg});modal.close();break;
    case "copy":await navigator.clipboard.writeText(arg);showToast("تم نسخ الرمز");return;
    default:return;
  }
  await refresh();
  if(name==="demo"||name==="budgetdemo"||name==="logout")app.scrollTop=0;
}
function errorText(error){
  return error instanceof TypeError?"تعذر الاتصال برفد. حاول مرة أخرى.":error.message;
}
document.addEventListener("click",async e=>{
  const btn=e.target.closest("[data-do]");
  if(!btn||btn.disabled)return;
  btn.disabled=true;
  try{await action(btn);}
  catch(error){showToast(errorText(error));}
  finally{btn.disabled=false;}
});
document.addEventListener("change",async e=>{
  const el=e.target;
  if(el.name==="tracking"){
    const fields=document.querySelector("#questions");
    fields.disabled=fields.hidden=!el.checked;
  }
  if(el.type==="month"&&el.value&&el.value<=data.today.slice(0,7)){
    month=el.value;
    try{await refresh();}catch(error){showToast(errorText(error));}
  }
  if(el.id==="category")filterRows();
  if(el.id==="scope")updateDeals();
  if(el.id==="ad-filter"){offerScope=el.value;document.getElementById("ad-results").innerHTML=offerList(false);}
});
document.addEventListener("input",e=>{
  if(e.target.form?.id==="auth"){
    if(e.target.id==="pw-confirm")updateMatch(e.target.form);
    else refreshPassword(e.target.form);
  }
  if(e.target.matches("[data-money], [name=dependents]"))inputValue(e.target);
  if(e.target.closest("#profile"))estimate();
  if(e.target.id==="search")filterRows();
  if(e.target.name==="limit")updateDeals();
  if(e.target.id==="ad-search"){offerQuery=e.target.value;document.getElementById("ad-results").innerHTML=offerList(false);}
  if(e.target.form?.id==="offer")updateNet(e.target.form);
  if(e.target.form?.id==="threshold")previewLimit(e.target.form);
});
document.addEventListener("focusout",e=>{
  const el=e.target;
  if(el.matches("[data-money], [name=dependents]")&&!el.matches(":disabled")){
    inputValue(el,true);
    if(el.closest("#profile"))estimate();
  }
});
document.addEventListener("invalid",e=>{
  const el=e.target;
  if(el.matches("[data-money], [name=dependents]"))inputValue(el,true);
  if(el.name==="marital")el.setCustomValidity("اختر الحالة الاجتماعية.");
  if(el.closest(".question"))el.setCustomValidity("اختر إجابة عن هذا السؤال.");
  if(el.closest("#profile"))estimate();
},true);
document.addEventListener("change",e=>{
  const el=e.target;
  if(el.name==="marital")el.setCustomValidity("");
  if(el.closest(".question"))el.closest(".question").querySelectorAll("input").forEach(option=>option.setCustomValidity(""));
});
async function save(form){
  const f=new FormData(form), fields=Object.fromEntries(f);
  for(const el of form.querySelectorAll("[data-money]:enabled")){
    const value=inputValue(el,true);
    if(value===null){el.focus();return;}
    fields[el.name]=(value/100).toFixed(2);
  }
  let reply;
  if(form.id==="adminlogin"){
    await request("adminlogin",fields);
    form.reset();
    page="admin";month="";
  }else if(form.id==="auth"){
    if(loginMode==="register" && (!(await refreshPassword(form)) || !updateMatch(form))){
      form.reportValidity();
      return;
    }
    await request(loginMode,fields);page="home";month="";
  }else if(form.id==="profile"){
    const tracking=f.has("tracking");
    fields.dependents=digits(f.get("dependents"));
    for(const key of Object.keys(fixedNames))fields[key]??="0";
    if(!f.has("hasBills")&&Object.keys(fixedNames).some(k=>data.plan?.[k]>0)&&!window.confirm("سيصبح مجموع الالتزامات الشهرية صفرا بدءا من هذا الشهر. هل تريد المتابعة؟"))return;
    if(data.profile.tracking&&!tracking&&!window.confirm("حفظ هذا التغيير يمسح إجابات التحليل والمشاعر من جميع عملياتك. هل تريد المتابعة؟"))return;
    const answers=tracking?Object.fromEntries(questions.map(([key])=>[key,f.get(key)])):null;
    const {marital,dependents,salary,rent,bills,debt,school,family}=fields;
    reply=await request("profile",{marital,dependents,salary,rent,bills,debt,school,family,month,tracking,answers,shareBudget:tracking&&f.has("shareBudget")});
    reply.message=reply.message?"تم الحفظ. "+reply.message:(data.demo?"تم حفظ تعديلاتك في الحساب التجريبي":"تم حفظ بياناتك");
    page="home";
  }else if(form.id==="advice"){
    reply=await request("recommend",{month,shareBudget:true,previewKey:data.previewKey});
    await refresh();
    modal.close();
    document.querySelector("#adviceCard")?.scrollIntoView({block:"nearest"});
    showToast(reply.message);
    return;
  }else if(form.id==="newExpense"){
    reply=await request("expenses",{rows:[fields]});month=fields.date.slice(0,7);
  }else if(form.id==="upload"){
    if(fields.file.size>2000000)throw new Error("اختر ملفا لا يتجاوز 2 ميجابايت.");
    statementFile=fields.file;
    return readStatement(form);
  }else if(form.id==="mapStatement"){
    if(fields.header && Number(fields.header)!==statementInfo.header)
      return readStatement(form,{header:fields.header});
    statementChoice=fields;
    return readStatement(form,fields);
  }else if(form.id==="confirm"){
    const rows=importRows.map((r,i)=>f.has("keep"+i)?{...r,category:f.get("cat"+i)}:null).filter(Boolean);
    if(!rows.length)throw new Error("حدد عملية واحدة على الأقل.");
    reply=await request("expenses",{imported:true,rows});
    month=rows.map(r=>r.date).sort().at(-1).slice(0,7);importRows=[];page="expenses";
  }else if(form.id==="accountAction"){
    const {task,id}=form.dataset;
    if(!data.admin||!data.localAccounts||!form.accountEmail)return;
    if(task==="deleteAccount"&&!form.querySelector("#deleteAck").checked)return;
    reply=await request("admin",{task,id,email:form.accountEmail,confirmed:true});
    modal.close();
    accountList=[];
    try{await refresh();}
    catch(error){
      adminUnavailable=true;
      if(document.querySelector(".ad-body"))render();
      showToast("تم تنفيذ الطلب. حدّث الصفحة لمراجعة الحسابات.");return;
    }
    if(data.admin)showToast(reply.message||"تم تحديث الحساب");
    return;
  }else if(["threshold","offer","removeOffer"].includes(form.id)){
    const task=form.id==="removeOffer"?"remove":form.id;
    if(fields.offerId){fields.id=fields.offerId;delete fields.offerId;}
    reply=await request("admin",{...fields,task});
    if(task==="offer"){offerScope="all";offerQuery="";adminTab="catalog";}
    modal.close();
    try{await refresh();}
    catch(error){
      adminUnavailable=true;
      if(document.querySelector(".ad-body"))render();
      showToast("تم الحفظ، لكن تعذّر تحديث الصفحة. حدّثها لرؤية التغيير.");return;
    }
    if(task==="offer"&&data.admin){
      const saved=data.catalog.find(o=>o.code===fields.code.trim());
      if(saved)document.querySelector('[data-do="editOffer:'+saved.id+'"]')?.closest(".ad-line")?.scrollIntoView({block:"nearest"});
    }
    showToast(reply.message||"تم الحفظ");
    return;
  }
  await refresh();
  modal.close();
  app.scrollTop=0;
  if(reply?.message)showToast(reply.message);
}
document.addEventListener("submit",async e=>{
  e.preventDefault();
  const form=e.target, btn=form.querySelector("button[type=submit]"), error=form.querySelector(".error");
  if(!btn||btn.disabled)return;
  const initial=btn.innerHTML;
  btn.disabled=true;
  error.hidden=true;
  btn.textContent=form.id==="advice"?"جار تحديث التوصيات…":form.id==="profile"?"جار إعداد تقريرك، يرجى الانتظار…":"لحظة من فضلك…";
  try{await save(form);}
  catch(err){error.textContent=errorText(err);error.hidden=false;}
  finally{btn.disabled=false;btn.innerHTML=initial;}
});
refresh().catch(err=>{app.textContent=errorText(err);});
