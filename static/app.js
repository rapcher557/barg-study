"use strict";
const $ = (s,root=document)=>root.querySelector(s);
const $$ = (s,root=document)=>[...root.querySelectorAll(s)];
const nf=new Intl.NumberFormat("fa-IR",{maximumFractionDigits:2});
const fmt=x=>x==null?"—":nf.format(x);
const pct=x=>x==null?"—":fmt(x)+"٪";
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const latin=x=>String(x).trim().replace(/[۰-۹]/g,c=>"۰۱۲۳۴۵۶۷۸۹".indexOf(c)).replace(/[٠-٩]/g,c=>"٠١٢٣٤٥٦٧٨٩".indexOf(c)).replace(/[٫]/g,".").replace(/[−–]/g,"-");
const digits=x=>String(x??"").replace(/\d/g,n=>"۰۱۲۳۴۵۶۷۸۹"[n]);
const dateToday=()=>new Intl.DateTimeFormat("fa-IR",{timeZone:"Asia/Tehran",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
const niceDate=()=>new Intl.DateTimeFormat("fa-IR",{timeZone:"Asia/Tehran",weekday:"long",month:"long",day:"numeric",year:"numeric"}).format(new Date());
const S={bio:"زیست‌شناسی",physics:"فیزیک",chem:"شیمی",math:"ریاضی",geo:"زمین‌شناسی"};
const statusName={active:"در حال آزمون",waiting:"منتظر دفترچه",review:"بازبینی کلید",graded:"کارنامه آماده"};
const paths={book:'<path d="M3 5q5-2 9 1 4-3 9-1v14q-5-2-9 1-4-3-9-1zM12 6v14"/>',grid:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 7h8M8 11h2m4 0h2m-8 4h2m4 0h2"/>',edit:'<path d="m4 16 11-11 4 4L8 20l-5 1zM13 7l4 4M12 20h9"/>',chart:'<path d="M3 4v16h18M6 15l4-5 4 2 5-7"/>',date:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',leaf:'<path d="M3 20q0-16 18-17 0 17-14 16m-4 2L16 8"/>'};
const icon=k=>`<svg class="icon" aria-hidden="true" viewBox="0 0 24 24">${paths[k]||""}</svg>`;
const empty=(k,t)=>`<div class="empty">${icon(k)}${t}</div>`;
const stat=(label,value,desc="")=>`<div class="stat"><span>${label}</span><strong>${value}</strong><em>${desc}</em></div>`;
const intro=(title,txt="")=>`<div class="intro"><a href="#home">میز مطالعه</a><h1>${title}</h1>${txt?`<p>${txt}</p>`:""}</div>`;
const heading=(title,link="",url="")=>`<div class="sectionhead"><h2>${title}</h2>${link?`<a href="${url}">${link} ←</a>`:""}</div>`;
const main=$("#main");
let token="",uid="",home,routeId=0,interval,poll,saveLater,saveChain=Promise.resolve(),sheet=null;
let filterSource="",filterStatus="",trendSubject="bio",trendSource="";
const tg=window.Telegram?.WebApp;
function notice(text){const n=$("#toast");n.textContent=text;n.classList.add("open");clearTimeout(notice.timer);notice.timer=setTimeout(()=>n.classList.remove("open"),4300)}
function ask(title,detail,ok){const d=$("#confirm");$("h2",d).textContent=title;$("p",d).textContent=detail;$('[value="ok"]',d).textContent=ok;d.returnValue="";d.showModal();return new Promise(resolve=>d.addEventListener("close",()=>resolve(d.returnValue==="ok"),{once:true}))}
async function api(url,method="GET",data){
 const result=await fetch("/api/"+url,{method,headers:{"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{})},body:data===undefined?undefined:JSON.stringify(data),cache:"no-store"});
 let obj;try{obj=await result.json()}catch{throw Error("پاسخ سرور خوانده نشد. اتصال را بررسی کن.")}
 if(!result.ok){const e=Error(typeof obj.detail==="string"?obj.detail:"اطلاعات فرم را بررسی کن.");e.status=result.status;throw e}return obj;
}
function art(){return '<div class="studyPhoto" aria-hidden="true"></div>'}
function examRows(exams){return exams.length?exams.map(e=>`<a class="examrow" href="#exam/${e.id}"><i class="smallmark">${icon(e.mode==="sheet"?"grid":"edit")}</i><div><strong>${esc(e.name)}</strong><small>${e.singleSubject?"تک‌درس "+S[e.singleSubject]+" · ":""}${esc(e.source)} · ${digits(e.date)}</small></div><span class="status ${e.status==="graded"?"":"warm"}">${statusName[e.status]}</span><span class="arrow">‹</span></a>`).join(""):empty("book","هنوز آزمونی در این بخش ثبت نشده است.")}
function dashboard(){
 const graded=home.exams.filter(e=>e.status==="graded"), full=graded.filter(e=>e.estimate?.complete);
 const active=home.exams.filter(e=>e.status!=="graded");
 const inProgress=active.find(e=>e.status==="active");
 const next=inProgress||active[0];
 const action=next?{href:"#exam/"+next.id,label:inProgress?"ادامهٔ پاسخ‌برگ":"پیگیری دفترچه و کلید",hint:next.name}
     :home.reviewDue?{href:"#practice",label:"مرور امروز",hint:fmt(home.reviewDue)+" سؤال برای حل دوباره آماده است."}
     :{href:"#new/sheet",label:"شروع آزمون",hint:"دفترچه‌ات را بردار و با زمان خودت شروع کن."};
 main.innerHTML=`<section class="hero studyHero">${art()}<div class="heroText"><div class="kicker">${icon("leaf")} کنکور تجربی · تیر ۱۴۰۶</div>
 <h1>میز مطالعهٔ پریا</h1><p>${esc(action.hint)}</p><a class="button heroButton" href="${action.href}">${action.label} ←</a></div>
 <div class="heroDate">${niceDate()}</div></section>
 <div class="actions"><a href="#notices" class="button">اطلاعیه‌ها ${home.notices?.length?"· "+fmt(home.notices.length):""}</a>${home.isAdmin?'<a href="#admin" class="button">پنل مدیر</a>':""}</div>
 ${heading("ثبت آزمون")}<div class="tiles"><a class="tile" href="#new/sheet"><span class="symbol">${icon("grid")}</span><div><h3>آزمون زمان‌دار</h3><p>دفترچه و پاسخ‌برگ دیجیتال</p></div><span class="arrow">←</span></a>
 <a class="tile" href="#new/manual"><span class="symbol">${icon("edit")}</span><div><h3>درصدهای آماده</h3><p>ثبت نتیجه و دریافت کارنامه</p></div><span class="arrow">←</span></a></div>
 <div class="stats">${stat("آزمون‌های دفتر",fmt(home.exams.length))}${stat("تراز تمرینی اخیر",fmt(full[0]?.estimate.taraz),"آخرین آزمون پنج‌درسی")}${stat("در انتظار تکمیل",fmt(active.length))}</div>
 ${focusPanel()}<div class="deskColumns"><div><section class="panel"><div class="sectionhead"><div><p class="kicker">به ترتیب تاریخ حل</p><h2>دفتر کارنامه‌ها</h2></div><a href="#history">تاریخچه ←</a></div>${graded.length?examRows(graded.slice(0,4)):empty("chart","اولین کارنامه‌ات اینجا می‌آید.")}</section>
 ${active.length?heading("ادامهٔ کار")+`<div class="panel">${examRows(active.slice(0,3))}</div>`:""}</div>${goalPanel()}</div>`;
}
const sourcesOptions=()=>[...new Set(home.exams.map(e=>e.source))].map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join("");
function historyView(){
 main.innerHTML=intro("تاریخچهٔ آزمون‌ها","دفترچه، پاسخ‌برگ یا کارنامهٔ هر نوبت را از همین‌جا باز کن.")+`<div class="actions"><a class="button" href="#new/sheet">آزمون زنده / تک‌درس</a><a class="button" href="#new/manual">ثبت درصد / تک‌درس</a></div><div class="panel"><div class="filters"><label>منبع <select id="source"><option value="">همهٔ منابع</option>${sourcesOptions()}</select></label>
 <label>وضعیت <select id="status"><option value="">همه</option>${Object.entries(statusName).map(([k,v])=>`<option value="${k}">${v}</option>`).join("")}</select></label><button id="export">دریافت JSON</button></div><p class="help">در تلگرام می‌توانی با ارسال /backup در چت بات هم نسخهٔ قابل انتقال دفترت را بگیری.</p><div id="list"></div></div>`;
 $("#source").value=filterSource;$("#status").value=filterStatus;
 const update=()=>{$("#list").innerHTML=examRows(home.exams.filter(e=>(!filterSource||e.source===filterSource)&&(!filterStatus||e.status===filterStatus)))};
 $("#source").onchange=e=>{filterSource=e.target.value;update()};$("#status").onchange=e=>{filterStatus=e.target.value;update()};update();
 $("#export").onclick=async()=>{try{const data=await api("export");const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="pariya.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),2500)}catch(e){notice(e.message)}};
}
function readPercentages(form, single=null) {
 const result={};
 for(const subject of Object.keys(S)){
   if(single&&subject!==single)continue;
   const raw=latin(form.elements["p-"+subject].value).replace(/[٪%]$/,"").trim().replace(/^\+/,"");
   if(!raw)continue;
   if(!/^-?(?:\d+(?:\.\d+)?|\.\d+)$/.test(raw)||Number(raw)<-100/3||Number(raw)>100)throw Error("درصد "+S[subject]+" را بررسی کن.");
   result[subject]=Number(raw);
 }
 if(!Object.keys(result).length)throw Error("حداقل درصد یک درس را وارد کن.");
 return result;
}
function examForm(mode){
 const manual=mode==="manual";const req=crypto.randomUUID();
 main.innerHTML=intro(manual?"ثبت درصدهای آماده":"ساخت پاسخ‌برگ",manual?"درصد خام کارنامه را با علامت منفی یا اعشار وارد کن.":"دفترچهٔ سؤال را کنار دستت بگذار. زمان با زدن دکمهٔ شروع حساب می‌شود.")+`<form id="examform" class="stack"><section class="panel stack"><h2>مشخصات آزمون</h2><label class="field">نوع آزمون<select id="singleSubject"><option value="">آزمون چنددرسی</option>${Object.entries(S).map(([s,l])=>`<option value="${s}">آزمون تک‌درس · ${l}</option>`).join("")}</select></label><div class="fieldgrid">
 <label class="field">نام آزمون<input name="name" maxlength="90" required placeholder="مثلاً ماز ۱۶ آبان ۱۴۰۴"></label><label class="field">مؤسسه یا منبع<input name="source" list="providers" required maxlength="45" placeholder="انتخاب یا تایپ کن"><datalist id="providers">${["ماز","قلم‌چی","خیلی سبز","کنکور سراسری","سنجش","آزمون شخصی"].map(s=>`<option value="${s}">`).join("")}</datalist></label>
 <label class="field">تاریخ حل آزمون<input dir="ltr" name="date" required value="${dateToday()}"><small>نمودار پیشرفت بر اساس این تاریخ مرتب می‌شود.</small></label>
 <label class="field">تاریخ اصلی دفترچه (اختیاری)<input dir="ltr" name="bookletDate" placeholder="۱۴۰۴/۰۸/۱۶"></label></div></section>
 ${manual?`<section class="panel"><h2>درصد خام درس‌ها</h2><p class="help">صفر یعنی درصد این درس صفر بوده. درسی را که در آزمون نبوده خالی بگذار.</p><div class="subjectgrid">${Object.entries(S).map(([s,l])=>`<label class="field">${l}<input inputmode="text" dir="ltr" name="p-${s}" placeholder="مثلاً ۴۲٫۵"></label>`).join("")}</div></section>`:
 `<section class="panel"><h2>زمان و شماره‌های دفترچه</h2><p class="help">شمارهٔ شروع و تعداد سؤال هر درس را از روی دفترچه وارد کن. برای حذف یک درس، تعداد آن را صفر بگذار.</p><div class="filters"><label>زمان (دقیقه) <input name="minutes" inputmode="numeric" value="۱۸۰" required size="5"></label><button type="button" id="sequential">شماره‌گذاری پیوسته</button></div>
 ${Object.entries(S).map(([s,l],i)=>`<div class="subform"><strong>${l}</strong><label class="field">از شماره<input dir="ltr" inputmode="numeric" name="start-${s}" value="${digits([1,46,76,111,141][i])}"></label><label class="field">تعداد سؤال<input dir="ltr" inputmode="numeric" name="count-${s}" value="${digits(home.subjects[s].count)}"></label></div>`).join("")}<div class="note" id="total"></div></section>`}
 <div class="actions"><button class="primary" type="submit">${manual?"ذخیره و دیدن کارنامه":"شروع زمان و باز کردن پاسخ‌برگ"} ←</button><a href="#home" class="button">بازگشت</a><span role="alert" class="error" id="formerr"></span></div></form>`;
 const f=$("#examform");const val=n=>f.elements[n].value.trim();
 const single=$("#singleSubject");
 const selected=()=>single.value?[single.value]:Object.keys(S);
 single.onchange=()=>{
   for(const s of Object.keys(S)){
     const input=f.elements[(manual?"p-":"count-")+s];
     input.closest(manual?"label":".subform").hidden=!!single.value&&single.value!==s;
   }
   if(!manual&&single.value)f.elements["start-"+single.value].value="۱";
   if(!manual)f.oninput();
 };
 if(!manual){
 const update=()=>{$("#total").textContent="تعداد کل سؤال‌ها · "+fmt(selected().reduce((a,s)=>a+(Number(latin(val("count-"+s)))||0),0))};
 f.oninput=update;update();$("#sequential").onclick=()=>{let n=1;for(const s of selected()){f.elements["start-"+s].value=digits(n);n+=Math.max(0,Number(latin(val("count-"+s)))||0)}update()};
 }
 f.onsubmit=async event=>{event.preventDefault();const btn=$('button[type="submit"]',f);btn.disabled=true;$("#formerr").textContent="";
 try{const body={requestId:req,mode,singleSubject:single.value||null,name:val("name"),source:val("source"),date:latin(val("date")),bookletDate:latin(val("bookletDate"))};
 if(manual){body.percentages=readPercentages(f,single.value)}
 else{body.minutes=Number(latin(val("minutes")));body.blocks=[];for(const s of selected()){const count=Number(latin(val("count-"+s)));if(!Number.isInteger(count)||count<0)throw Error("تعداد سؤال "+S[s]+" معتبر نیست.");if(count>0)body.blocks.push({subject:s,count,start:Number(latin(val("start-"+s)))})}}
 const e=await api("exams","POST",body);location.hash="exam/"+e.id;
 }catch(e){$("#formerr").textContent=e.message;btn.disabled=false}};
}
function entries(e){return e.blocks.flatMap(b=>Array.from({length:b.count},(_,i)=>({n:String(b.start+i),s:b.subject})))}
function localKey(e){return "barg-sheet-"+uid+"-"+e.id}
function stored(k){try{return JSON.parse(localStorage.getItem(k)||"null")}catch{return null}}
function storeLocal(k,v){try{if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,JSON.stringify(v));return true}catch{notice("ذخیرهٔ دستگاه در دسترس نیست. نشان ذخیرهٔ سرور را بررسی کن.");return false}}
function persist(x){return storeLocal(localKey(x.e),{rev:x.rev,answers:x.a,base:x.base})}
function syncText(x,t){if(sheet===x && $("#sync"))$("#sync").textContent=t}
function enqueueSave(x){
 x.queue=x.queue.catch(()=>{}).then(async()=>{
 if(!x.dirty||x.blocked)return;
 const snap={...x.a};const version=x.ver;
 try{syncText(x,"در حال ذخیره…");const resp=await api("exams/"+x.e.id+"/answers","PUT",{rev:x.rev,answers:snap});
 x.rev=resp.rev;x.base=snap;
 if(version===x.ver){x.dirty=false;storeLocal(localKey(x.e),null);syncText(x,"روی سرور ذخیره شد")}else{persist(x)}
 }catch(err){if(err.status===409){x.blocked=true;syncText(x,"تعارض نسخه · دوباره باز کن")}else syncText(x,"ارسال نشد · تلاش دوباره");throw err}
 });return x.queue;
}
function mergeDraft(saved, server, useDeviceConflicts){
 const merged={...server};let conflicts=0;
 for(const n of Object.keys({...saved.answers,...saved.base})){
    const base=saved.base?.[n],local=saved.answers[n],remote=server[n];
    if(local===base)continue;
    if(remote!==base&&remote!==local){conflicts++;if(!useDeviceConflicts)continue}
    if(local===undefined)delete merged[n];else merged[n]=local;
 }
 return {merged,conflicts};
}
async function sheetView(e){
 const viewId=routeId;
 const clockOrigin=e.receivedAt??Date.now();
 const x={e,rev:e.rev,a:{...e.answers},base:{...e.answers},ver:0,dirty:false,blocked:false,queue:Promise.resolve(),tab:e.blocks[0].subject};
 const saved=stored(localKey(e));
 if(saved?.answers){
   let draft=mergeDraft(saved,e.answers,false);
   if(draft.conflicts && await ask("کدام پاسخ را نگه دارم؟",fmt(draft.conflicts)+" پاسخ روی دو دستگاه تغییر کرده است. برای همین سؤال‌ها «پاسخ دستگاه» را بزن یا با «برگشت» پاسخ سرور را نگه دار. سایر تغییرهای آفلاین بازیابی می‌شوند.","پاسخ دستگاه")){
       draft=mergeDraft(saved,e.answers,true);
   }
   if(viewId!==routeId)return;
   x.a=draft.merged;x.dirty=JSON.stringify(x.a)!==JSON.stringify(e.answers);
   if(!x.dirty)storeLocal(localKey(e),null);
 }
 sheet=x;
 main.innerHTML=intro(esc(e.name),"دفترچهٔ سؤال را باز کن. سؤال‌های نزده را خالی بگذار.")+`<section class="panel stack"><div class="timerbar"><div><small>زمان باقی‌مانده</small> <b id="clock" dir="ltr"></b></div><span id="sync" role="status">${x.dirty?"در انتظار ذخیره":"روی سرور ذخیره شد"}</span></div>
 <p class="warn" id="expired" role="status" hidden>زمان آزمون تمام شد. پاسخ‌هایت حفظ شده‌اند؛ پاسخ‌برگ را تحویل بده.</p>
 <div><div class="legend"><b id="answered"></b><span id="remaining"></span></div><div class="progress"><i id="bar"></i></div></div>
 <div id="tabs" class="tabs"></div><div id="questions"></div>
 <div class="actions"><button id="submitSheet" class="primary">تحویل پاسخ‌برگ ←</button><button id="saveNow">ذخیرهٔ پاسخ‌ها</button></div><p id="sheeterr" class="error" role="alert"></p></section>`;
 const qs=entries(e);
 const measure=()=>{let a=Object.keys(x.a).length;$("#answered").textContent=fmt(a)+" پاسخ داده‌شده";$("#remaining").textContent=fmt(qs.length-a)+" نزده";$("#bar").style.width=a/qs.length*100+"%"};
 function renderQuestions(){
 $("#tabs").innerHTML=e.blocks.map(b=>`<button class="${b.subject===x.tab?"on":""}" data-tab="${b.subject}">${S[b.subject]}</button>`).join("");
 $("#questions").innerHTML=qs.filter(q=>q.s===x.tab).map(({n})=>`<div class="question" data-n="${n}"><b>سؤال ${fmt(n)}</b><div class="opts">${[1,2,3,4].map(o=>`<button aria-label="سؤال ${fmt(n)} گزینه ${fmt(o)}" aria-pressed="${x.a[n]===o}" data-v="${o}" class="pick ${x.a[n]===o?"on":""}">${fmt(o)}</button>`).join("")}</div><button class="erase" data-v="0" aria-label="پاک کردن پاسخ سؤال ${fmt(n)}">پاک</button></div>`).join("");measure()}
 renderQuestions();
 $("#tabs").onclick=ev=>{if(ev.target.dataset.tab){x.tab=ev.target.dataset.tab;renderQuestions();if(x.expired)for(const btn of $$("#questions button"))btn.disabled=true}};
 $("#questions").onclick=ev=>{const b=ev.target.closest("[data-v]");if(!b||x.submitting||x.blocked||x.expired||Date.now()+offset>=e.deadline*1000)return;const row=b.closest("[data-n]"),n=row.dataset.n,v=Number(b.dataset.v);
 if(v)x.a[n]=v;else delete x.a[n];x.ver++;x.dirty=true;syncText(x,persist(x)?"روی دستگاه ذخیره شد":"در انتظار ذخیرهٔ سرور");
 for(const o of $$(".pick",row)){const on=Number(o.dataset.v)===x.a[n];o.classList.toggle("on",on);o.setAttribute("aria-pressed",on)}measure();
 clearTimeout(saveLater);saveLater=setTimeout(()=>enqueueSave(x).catch(()=>{}),320)};
 const offset=e.serverTime*1000-clockOrigin;
 const tick=()=>{const secs=Math.max(0,Math.ceil((e.deadline*1000-Date.now()-offset)/1000));$("#clock").textContent=digits([Math.floor(secs/3600),Math.floor(secs%3600/60),secs%60].map(n=>String(n).padStart(2,"0")).join(":"));$("#expired").hidden=secs!==0;
 if(secs===0&&!x.expired){x.expired=true;for(const b of $$("#questions button"))b.disabled=true}};
 tick();interval=setInterval(tick,500);
 $("#saveNow").onclick=async()=>{try{if(x.blocked)return route();await enqueueSave(x);notice("پاسخ‌ها روی سرور ذخیره شد.")}catch(err){notice(err.message)}};
 $("#submitSheet").onclick=async()=>{
 if(!await ask("پاسخ‌برگ تحویل شود؟",fmt(qs.length-Object.keys(x.a).length)+" سؤال نزده می‌ماند. پس از تحویل، نوبت فرستادن دفترچهٔ پاسخ است.","تحویل پاسخ‌برگ")||sheet!==x)return;
 x.submitting=true;$("#submitSheet").disabled=true;clearTimeout(saveLater);
 try{await x.queue.catch(()=>{});await api("exams/"+e.id+"/submit","POST",{rev:x.rev,answers:{...x.a}});x.dirty=false;storeLocal(localKey(e),null);if(sheet===x){sheet=null;await route()}}
 catch(err){if(sheet===x){$("#sheeterr").textContent=err.message;x.submitting=false;$("#submitSheet").disabled=false}}};
 if(x.dirty)enqueueSave(x).catch(()=>{});
}
function extraction(e,n){const hits=e.extracted[n]||[];const options=[...new Set(hits.map(h=>h.option))];return {options,hits,choice:options.length===1?options[0]:null}}
function review(e,editing=false){
 const qs=entries(e),working=e.uploads.some(u=>u.status==="queued"||u.status==="running"),draftKey="barg-key-"+uid+"-"+e.id;
 const cached=stored(draftKey),key={};for(const {n} of qs){const value=e.key[n]??extraction(e,n).choice;if(value!=null)key[n]=value}
 const edits=cached&&(cached.keyVersion===undefined?(!e.keyRevision&&cached.confirmed===(e.confirmed||0)):cached.keyVersion===(e.keyRevision??e.confirmed??0))?cached.changes||{}:{};
 for(const [n,v] of Object.entries(edits)){if(v===null)delete key[n];else key[n]=v}
 const keep=()=>storeLocal(draftKey,{keyVersion:e.keyRevision??e.confirmed??0,changes:edits});
 main.innerHTML=intro(esc(e.name),editing?"اصلاح کلید و محاسبهٔ مجدد کارنامه":"پاسخ‌برگت تحویل شده و برای این آزمون محفوظ است.")+`<div class="stack">
 <section class="panel stack"><h2>دفترچهٔ پاسخ آزمون</h2><p>اسکرین‌شات‌های کلید را تکی یا در یک آلبوم بفرست، یا PDF را در چت بات ارسال کن و «${esc(e.name)}» را انتخاب کن. برای خواندن چند صفحهٔ مشخص، شمارهٔ صفحه‌های PDF را در توضیح فایل بنویس؛ مثلاً ۲-۴،۶.</p>
 <p class="help">${home.ai?"صفحه‌های دارای چیدمان تصویری یا نامشخص برای استخراج گزینه‌ها به مدل NVIDIA ارسال می‌شوند.":"خواندن محلی متن فعال است. برای دفترچه‌های اسکن‌شده، کلید را دستی وارد کن یا مدل تصویری را در سرور فعال کن."}</p>
 ${e.uploads.map(u=>`<div class="note">${esc(u.name)} · ${({queued:"در صف",running:"در حال خواندن",done:"بررسی شد",failed:"ناموفق"})[u.status]}${u.pages?" · "+fmt(u.pages)+" صفحه":""} ${u.detected!=null?" · "+fmt(u.detected)+" سؤال شناسایی‌شده":""} ${esc(u.warning||"")}</div>`).join("")}
 <div class="actions"><button id="refreshKey">بررسی وضعیت دفترچه</button>${tg?.initData?'<button id="toChat">بازگشت به چت بات</button>':""}</div></section>
 <section class="panel"><div class="sectionhead"><h2>بازبینی کلید</h2><span class="chip" id="keyCount"></span></div><p class="help">شماره و گزینه را با دفترچه تطبیق بده. «حذف از تصحیح» فقط برای سؤال حذف‌شده است. گزینه‌های نامشخص یا متعارض به انتخاب تو نیاز دارند.</p>
 <div class="filters"><label><input style="width:auto;min-height:20px" type="checkbox" id="uncertain"> فقط سؤال‌های تعیین‌تکلیف‌نشده</label></div><div id="keyrows"></div>
 <div class="actions"><button class="primary" id="confirmKey" ${working?"disabled":""}>تأیید کلید و ساخت کارنامه ←</button></div><p class="error" role="alert" id="keyerr"></p></section></div>`;
 function labels(){const n=Object.keys(key).length;$("#keyCount").textContent=fmt(n)+" از "+fmt(qs.length)}
 function rows(){$("#keyrows").innerHTML=qs.filter(({n})=>!$("#uncertain").checked||key[n]===undefined).map(({n,s})=>{const {options,hits}=extraction(e,n);const evidence=hits.length?hits.map(h=>`${fmt(h.option)} (${esc(h.file)}، ص ${fmt(h.page)})`).join("، "):"دستی / خوانده نشده";return `<div class="reviewrow"><b>${fmt(n)}</b><div class="evidence">${S[s]} · ${options.length>1?"تعارض · ":""}${evidence}</div><select aria-label="کلید سؤال ${fmt(n)}" class="selectkey" data-n="${n}" ${working?"disabled":""}><option value="">نامشخص</option>${[1,2,3,4,0].map(v=>`<option value="${v}" ${key[n]===v?"selected":""}>${v?"گزینهٔ "+fmt(v):"حذف از تصحیح"}</option>`).join("")}</select></div>`}).join("");labels()}
 rows();$("#uncertain").onchange=rows;$("#keyrows").onchange=ev=>{const b=ev.target;const n=b.dataset.n;if(b.value===""){delete key[n];edits[n]=null}else{key[n]=Number(b.value);edits[n]=key[n]}keep();if($("#uncertain").checked)rows();else labels()};
 $("#refreshKey").onclick=()=>route();if($("#toChat"))$("#toChat").onclick=()=>tg.close();
 $("#confirmKey").onclick=async()=>{if(Object.keys(key).length!==qs.length){$("#keyerr").textContent="ابتدا گزینه یا وضعیت حذف همهٔ سؤال‌ها را مشخص کن.";$("#uncertain").checked=true;rows();return}
 if(!await ask("کلید تأیید شود؟","کارنامه با همین کلید محاسبه می‌شود. بعداً می‌توانی کلید را اصلاح کنی.","تأیید و تصحیح"))return;
 try{await api("exams/"+e.id+"/key","POST",{rev:e.rev,key});storeLocal(draftKey,null);if(location.hash.startsWith("#key/"))location.hash="exam/"+e.id;else await route()}catch(err){$("#keyerr").textContent=err.message}};
 if(working)poll=setTimeout(route,5000);
}
function historyPanel(h){
 const range=h.status==="matched"?`<strong class="big">${fmt(h.low)} تا ${fmt(h.high)}</strong>`:"";
 return `<section class="panel stack"><h2>مقایسه با کنکورهای گذشته</h2>${range?"<small>بازهٔ رتبهٔ کشوری نمونه‌های مشابه</small>":""}${range}<p>${h.status==="incomplete"?"برای مقایسه، درصد هر پنج درس لازم است.":esc(h.note)}</p>
 <span class="help">${fmt(h.sampleCount)} کارنامهٔ نزدیک از ${fmt(h.totalSamples)} نمونهٔ منتشرشده · رتبهٔ کشوری</span>
 ${h.examples.length?`<div class="tablebox"><table><thead><tr><th>سال</th><th>رتبه</th><th>تراز سوابق</th><th>نمره کل نهایی</th>${Object.values(S).map(l=>`<th>${l}</th>`).join("")}<th>منبع</th></tr></thead><tbody>${h.examples.map(r=>`<tr><td>${fmt(r.year).replace("٬","")}</td><td>${fmt(r.rank)}</td><td>${fmt(r.academicScore)}</td><td>${fmt(r.finalScore)}</td>${Object.keys(S).map(s=>`<td>${pct(r.percentages[s])}</td>`).join("")}<td><a target="_blank" rel="noopener" href="${esc(r.source)}">کارنامه ↗</a></td></tr>`).join("")}</tbody></table></div>`:""}</section>`;
}
function modelNote(single){return `<details><summary>روش محاسبه و فرض‌های تراز</summary><p>درصد خام برابر است با ۱۰۰ × (۳ × درست − غلط) ÷ (۳ × سؤال‌های قابل تصحیح). نزده امتیاز صفر دارد. برای هر درس، تراز تمرینی برابر است با ۵۰۰۰ + ۱۰۰۰ × (درصد − میانگین فرضی) ÷ انحراف معیار فرضی. تراز کلی میانگین وزنی درس‌های حاضر است.</p>
 <div class="tablebox"><table><thead><tr><th>درس</th><th>ضریب</th><th>میانگین فرضی</th><th>انحراف معیار فرضی</th></tr></thead><tbody>${Object.values(home.subjects).map(s=>`<tr><td>${s.label}</td><td>${fmt(s.weight)}</td><td>${fmt(s.mean)}</td><td>${fmt(s.sd)}</td></tr>`).join("")}</tbody></table></div><p>رتبهٔ شبیه‌سازی در جامعهٔ فرضی ${single?"۱٬۰۰۰":"۱۰۰٬۰۰۰"} نفری با توزیع نرمال ${single?"برای همان درس":"و همبستگی فرضی ۰٫۵ میان درس‌ها"} محاسبه می‌شود. نمرهٔ نهایی سنجش به جامعهٔ واقعی همان نوبت و سوابق تحصیلی هم بستگی دارد.</p>
 <a href="https://blog.taraz.org/wp-content/uploads/2025/08/vijeh-nameh-1404-01.pdf" target="_blank" rel="noopener">نمونهٔ کارنامهٔ سنجش ۱۴۰۴، صفحهٔ ۳۳ ↗</a> · <a target="_blank" rel="noopener" href="https://aghigh.ac.ir/files/%D9%BE%DB%8C%DA%A9%20%D8%B3%D9%86%D8%AC%D8%B4%201440.pdf#page=8">پیک سنجش، شمارهٔ ۱۴۴۰، توضیح رتبه و سهمیه ↗</a></details>`}
function cohortPanel(e){
 const g=e.cohort||{}, rank=g.rank, size=g.population;
 const numeric=(key,label,value)=>`<label class="field">${label}<input name="${key}" dir="ltr" inputmode="text" value="${esc(value??"")}"></label>`;
 const fields=Object.entries(S).filter(([s])=>e.result.percentages[s]!=null);
 return `<section class="panel stack"><h2>جایگاه در همین آزمون</h2><p>${esc(e.source)} · ${esc(e.name)}</p>
 ${rank||size||g.taraz!=null?`<div class="stats">${stat("تراز مؤسسه",fmt(g.taraz))}${stat("رتبهٔ "+esc(g.scope),fmt(rank))}${stat("جمعیت همین گروه",fmt(size))}</div>`:""}
 ${rank&&size?`<p>با رتبهٔ ${fmt(rank)} از ${fmt(size)}، نسبتِ رتبه به جمعیت گروه ${pct(100*rank/size)} است.</p>`:""}
 <details><summary>ثبت یا اصلاح آمار از روی کارنامهٔ مؤسسه</summary><form id="cohortForm" class="stack"><p class="help">رتبه و تعداد شرکت‌کنندگان را از یک گروه بردار. هر عددی که مؤسسه منتشر نکرده خالی بگذار.</p>
 <div class="fieldgrid"><label class="field">گروه مقایسه<select name="scope">${["کشوری","منطقه","استان","شهر","مدرسه","سایر"].map(x=>`<option ${g.scope===x?"selected":""}>${x}</option>`).join("")}</select></label>
 ${numeric("rank","رتبه در گروه",rank)}${numeric("population","تعداد شرکت‌کنندگان گروه",size)}${numeric("taraz","تراز اعلام‌شدهٔ مؤسسه",g.taraz)}</div>
 ${e.singleSubject?numeric("subjectSD","انحراف معیار درصد همین درس در همین گروه (اختیاری)",g.subjectSD):""}
 <h3>میانگین درصد گروه در هر درس</h3><div class="subjectgrid">${fields.map(([s,l])=>numeric(s,l,g.means?.[s])).join("")}</div><button type="submit">ذخیرهٔ آمار آزمون</button></form></details>
 ${e.singleSubject&&g.subjectSD>0&&g.means?.[e.singleSubject]!=null&&e.result.percentages[e.singleSubject]!=null?stat("تراز استاندارد با آمار همین گروه",fmt(Math.round(5000+1000*(e.result.percentages[e.singleSubject]-g.means[e.singleSubject])/g.subjectSD)),"مقیاس تمرینی با مرکز ۵۰۰۰ و انحراف معیار ۱۰۰۰"):""}
 ${!rank&&!size&&g.taraz==null?"<p class='help'>برای مقایسه با شرکت‌کنندگان همین آزمون، آمار کارنامهٔ مؤسسه را وارد کن.</p>":""}</section>`;
}
function bindCohort(e){
 const form=$("#cohortForm");
 form.onsubmit=async ev=>{
   ev.preventDefault();const button=form.querySelector("button");button.disabled=true;
   try{
     const read=k=>{const raw=latin(form.elements[k]?.value??"").replace(/[٬,]/g,"");if(!raw)return null;
       if(!/^-?(?:\d+|\d*\.\d+)$/.test(raw)||!Number.isFinite(Number(raw)))throw Error("عدد واردشده را بررسی کن.");return Number(raw)};
     const means={};for(const s of Object.keys(S)){const v=read(s);if(v!=null)means[s]=v}
     await api("exams/"+e.id+"/cohort","PUT",{rev:e.rev,scope:form.elements.scope.value,rank:read("rank"),population:read("population"),taraz:read("taraz"),subjectSD:read("subjectSD"),means});
     await route();
   }catch(err){notice(err.message)}finally{button.disabled=false}
 };
}
function personalPanel(e){
 const rows=Object.entries(S).filter(([s])=>e.result.percentages[s]!=null);
 const comparison=rows.map(([s,label])=>{
   const value=e.result.percentages[s],mean=e.cohort?.means?.[s];
   const earlier=(home.series[s]?.points||[]).filter(p=>p.date<e.date&&home.exams.some(x=>x.id===p.id&&x.source===e.source&&(x.singleSubject||null)===(e.singleSubject||null))).slice(-3);
   const sorted=earlier.map(p=>p.value).sort((a,b)=>a-b);
   const mid=Math.floor(sorted.length/2);
   const median=sorted.length?(sorted[mid]+sorted[Math.floor((sorted.length-1)/2)])/2:null;
   const delta=v=>v==null?"—":(v>0?"+":"")+fmt(v);
   const c=e.result.counts?.[s],answered=c?c.correct+c.wrong:0;
   return `<tr><th>${label}</th><td>${pct(value)}</td><td>${pct(mean)}</td><td>${delta(mean==null?null:value-mean)}</td><td>${median==null?"—":pct(median)+" ("+fmt(sorted.length)+")"}</td><td>${delta(median==null?null:value-median)}</td>${e.result.counts?`<td>${answered?pct(100*c.correct/answered):"—"}</td><td>${fmt(100*c.wrong/(3*(answered+c.blank)))}</td>`:""}</tr>`;
 });
 let next="";
 if(e.result.counts){
   const ranked=rows.map(([s,label])=>{
     const {correct,wrong,blank}=e.result.counts[s];
     return {label,wrong,loss:100*wrong/(3*(correct+wrong+blank))};
   }).filter(x=>x.wrong>0).sort((a,b)=>b.loss-a.loss);
   if(ranked.length){const first=ranked[0];next=`<p class="note"><b>برای مرور بعدی</b> · از ${fmt(first.wrong)} پاسخ غلط ${first.label} شروع کن. نمرهٔ منفی این درس ${fmt(first.loss)} واحد درصد از نمرهٔ خام کم کرده؛ بیشترین افت در این آزمون.</p>`;}
 }
 return `<section class="panel stack"><h2>در هر درس کجا ایستاده‌ای؟</h2>${next}<p>مبنای شخصی، میانهٔ حداکثر سه آزمون قبلی هم‌نوع از همین منبع در تاریخ‌های قبل است. تعداد آزمون‌ها در پرانتز آمده و اختلاف‌ها بر حسب واحد درصد هستند. دشواری دفترچه‌ها می‌تواند متفاوت باشد.</p><div class="tablebox"><table><thead><tr><th>درس</th><th>پریا</th><th>میانگین گروه</th><th>فاصله از گروه</th><th>مبنای شخصی</th><th>تغییر شخصی</th>${e.result.counts?"<th>دقت پاسخ‌ها</th><th>افت بابت نمرهٔ منفی</th>":""}</tr></thead><tbody>${comparison.join("")}</tbody></table></div>${e.result.counts?"<p class='help'>دقت، سهم پاسخ‌های درست از سؤال‌های جواب‌داده است. افت نشان می‌دهد اگر سؤال‌های غلط را سفید می‌گذاشتی، درصد این درس چند واحد بالاتر می‌رفت.</p>":""}</section>`;
}
function report(e){
 const r=e.result,p=r.percentages,m=r.estimate,c=r.counts,tot=c?Object.values(c).reduce((a,v)=>({correct:a.correct+v.correct,wrong:a.wrong+v.wrong,blank:a.blank+v.blank,excluded:a.excluded+v.excluded}),{correct:0,wrong:0,blank:0,excluded:0}):null;
 main.innerHTML=intro("کارنامهٔ آزمون",esc(e.source)+" · تاریخ حل "+digits(e.date)+(e.bookletDate?" · تاریخ دفترچه "+digits(e.bookletDate):""))+`<div class="stack"><section class="panel reporttop"><div class="kicker">${icon("book")} ${e.mode==="manual"?"ثبت درصد":"پاسخ‌برگ تصحیح‌شده"}</div><h2>${esc(e.name)}</h2></section>
 ${e.singleSubject?`<section class="panel"><h2>کارنامهٔ تک‌درس · ${S[e.singleSubject]}</h2>${stat("درصد خام",pct(p[e.singleSubject]))}${stat("تراز تمرینی درس",fmt(m?.taraz),"مبنای محاسبه، میانگین و پراکندگی فرضی همین درس است.")}</section>`:""}${cohortPanel(e)}${personalPanel(e)}
 <details class="panel"><summary>تراز تمرینی و جایگاه در جامعهٔ فرضی</summary><div class="stats">
 ${stat("تراز تمرینی"+(m&&!m.complete?" · جزئی":""),fmt(m?.taraz))}${stat("رتبهٔ شبیه‌سازی",fmt(m?.simRank))}${stat("جمعیت فرضی",fmt(m?.population))}</div>${modelNote(e.singleSubject)}</details>
 <section class="panel"><h2>عملکرد درس‌به‌درس</h2>${tot?`<p class="legend"><b>${fmt(tot.correct)} درست</b> · ${fmt(tot.wrong)} غلط · ${fmt(tot.blank)} نزده · ${fmt(tot.excluded)} حذف</p>`:'<p class="help">منبع این کارنامه درصدهای واردشدهٔ پریاست.</p>'}
 <div class="tablebox"><table><thead><tr><th>درس</th><th>درصد خام</th><th>تراز تمرینی</th>${c?"<th>درست</th><th>غلط</th><th>نزده</th><th>حذف</th>":""}</tr></thead><tbody>${Object.keys(S).filter(s=>!e.singleSubject||e.singleSubject===s).map(s=>`<tr><th>${S[s]}</th><td><b>${pct(p[s])}</b></td><td>${fmt(m?.subjectTaraz[s])}</td>${c?["correct","wrong","blank","excluded"].map(k=>`<td>${fmt(c[s]?.[k])}</td>`).join(""):""}</tr>`).join("")}</tbody></table></div></section>
 ${e.singleSubject?"":historyPanel(r.historical)}
 ${c?`<section class="panel"><div class="sectionhead"><h2>ریز پاسخ‌برگ</h2><a href="#key/${e.id}">اصلاح کلید</a></div><div class="filters"><label>نمایش <select id="rowfilter"><option value="">همهٔ سؤال‌ها</option><option>غلط</option><option>نزده</option><option>درست</option><option>حذف</option></select></label></div><div class="tablebox"><table><thead><tr><th>سؤال</th><th>درس</th><th>پاسخ پریا</th><th>گزینهٔ PDF</th><th>کلید تأییدشده</th><th>نتیجه</th></tr></thead><tbody id="comparison"></tbody></table></div></section>`:""}
 <div class="actions"><a class="button primary" href="#trends">دیدن روند پیشرفت ←</a>${e.mode==="manual"?`<a class="button" href="#edit/${e.id}">اصلاح درصدها</a>`:`<a class="button" href="#practice">دفتر مرور</a>`}<a class="button" href="#history">تاریخچه</a></div></div>`;
 bindCohort(e);
 if(c){const rows=()=>{$("#comparison").innerHTML=entries(e).map(({n,s})=>{const a=e.answers[n],k=e.key[n],v=k===0?"حذف":!a?"نزده":a===k?"درست":"غلط";if($("#rowfilter").value&&$("#rowfilter").value!==v)return "";const ex=extraction(e,n);return `<tr><td>${fmt(n)}</td><td>${S[s]}</td><td>${fmt(a)}</td><td>${ex.options.map(fmt).join(" / ")||"—"}</td><td>${k===0?"حذف":fmt(k)}</td><td class="${v==="غلط"?"bad":v==="درست"?"good":""}">${v}</td></tr>`}).join("")};rows();$("#rowfilter").onchange=rows}
}
function draw(canvas,pts){
 if(!pts.length)return;const box=canvas.getBoundingClientRect(),w=Math.max(200,box.width),h=200,dpr=window.devicePixelRatio||1;
 canvas.width=w*dpr;canvas.height=h*dpr;const c=canvas.getContext("2d");c.scale(dpr,dpr);c.direction="ltr";c.font="11px Pariya, sans-serif";
 const left=42,right=w-15,top=12,bottom=h-32,min=Math.min(0,Math.floor(Math.min(...pts.map(p=>p.value))/20)*20),max=100;
 const y=v=>bottom-(v-min)/(max-min)*(bottom-top),x=i=>pts.length===1?(right+left)/2:left+i*(right-left)/(pts.length-1);
 for(let n=min;n<=100;n+=20){c.strokeStyle="#d9dfcf";c.beginPath();c.moveTo(left,y(n));c.lineTo(right,y(n));c.stroke();c.fillStyle="#5f6c60";c.fillText(fmt(n),5,y(n)+4)}
 c.beginPath();pts.forEach((p,i)=>i?c.lineTo(x(i),y(p.value)):c.moveTo(x(i),y(p.value)));c.strokeStyle="#3c7050";c.lineWidth=3;c.stroke();
 c.lineTo(x(pts.length-1),bottom);c.lineTo(x(0),bottom);c.closePath();const grad=c.createLinearGradient(0,top,0,bottom);grad.addColorStop(0,"#7d9f6580");grad.addColorStop(1,"#e0e8d324");c.fillStyle=grad;c.fill();
 pts.forEach((p,i)=>{c.beginPath();c.arc(x(i),y(p.value),4,0,2*Math.PI);c.fillStyle="#386246";c.fill()});
 c.font="10px Pariya, sans-serif";c.fillStyle="#5f6c60";c.textAlign="left";c.fillText(digits(pts[0].date),left,bottom+21);
 if(pts.length>1){c.textAlign="right";c.fillText(digits(pts.at(-1).date),right,bottom+21)}
}
let observer;
let trajCounter=0;
async function trajectorySection(){
 const ticket=++trajCounter, holder=$("#trajectory");if(!holder)return;
 try{
 const data=await api("trajectory?source="+encodeURIComponent(trendSource));
 if(ticket!==trajCounter||!holder.isConnected)return;
 const r=data.recent,rows=Object.entries(data.performance);
 holder.innerHTML=`<h2>اگر با همین سطح ادامه بدهم</h2>${r?`<p class="help">میانگین درصد درس‌ها در ${fmt(r.exams.length)} آزمون پنج‌درسی اخیرِ منبع انتخاب‌شده. آخرین سه آزمون کامل در این سناریو سهم یکسان دارند.</p><div class="stats">${stat("تراز تمرینی",fmt(r.estimate.taraz))}${stat("رتبهٔ شبیه‌سازی",fmt(r.estimate.simRank),"از ۱۰۰٬۰۰۰ نفر فرضی")}${stat("نمونهٔ تاریخی نزدیک",fmt(r.historical.sampleCount))}</div><details><summary>آزمون‌های مبنا و مقایسهٔ تاریخی</summary><p>${r.exams.map(e=>`<a href="#exam/${e.id}">${esc(e.name)}</a>`).join(" · ")}</p>${e.singleSubject?"":historyPanel(r.historical)}</details>`:'<p class="help">با ثبت اولین آزمون شامل هر پنج درس، سناریوی وضعیت فعلی اینجا ساخته می‌شود.</p>'}
 ${rows.length?`<div class="sectionhead"><h3>دقت و مشارکت در پاسخ‌برگ‌ها</h3></div><p class="help">دقت، سهم درست از پاسخ‌های داده‌شده است. مشارکت، سهم سؤال‌های پاسخ‌داده‌شده از کل سؤال‌های قابل‌تصحیح است.</p><div class="tablebox"><table><thead><tr><th>درس</th><th>درست</th><th>غلط</th><th>نزده</th><th>دقت</th><th>مشارکت</th></tr></thead><tbody>${rows.map(([s,v])=>`<tr><th>${S[s]}</th><td>${fmt(v.correct)}</td><td>${fmt(v.wrong)}</td><td>${fmt(v.blank)}</td><td>${pct(v.accuracy)}</td><td>${pct(v.attempted)}</td></tr>`).join("")}</tbody></table></div>`:""}`;
 }catch(err){if(holder.isConnected)holder.textContent=err.message}
}
function trendView(){
 const ins=home.insight;
 main.innerHTML=intro("روند پیشرفت","تغییر درصد هر درس را بین نوبت‌های حل ببین. برای مقایسهٔ هم‌سطح‌تر، یک منبع را انتخاب کن.")+`<div class="stack"><section class="panel"><div class="sectionhead"><h2>نمودار درصد خام</h2><div class="filters"><label>منبع <select id="trendSource"><option value="">همه</option>${sourcesOptions()}</select></label></div></div><div id="trendTabs" class="tabs"></div><div id="trendBody"></div></section>
 <section class="panel" id="trajectory"></section><section class="panel"><h2>اولویت‌های مرور</h2><p class="help">پیشنهاد بر اساس آخرین درصد ثبت‌شدهٔ هر درس در همهٔ منابع</p><div id="localFocus" class="cardlist"></div>
 <div class="sectionhead"><h3>پیشنهاد مدل NVIDIA</h3>${ins.state==="error"?'<button id="retryAI">تلاش دوباره</button>':""}</div><div id="aiCards" class="cardlist"></div></section>
 <section class="panel"><h2>مقایسه با نمرهٔ کل نهایی</h2><p class="help">اگر نمرهٔ کل نهایی یک کارنامهٔ رسمی یا عددی برای بررسی یک سناریو داری، رتبه‌های ثبت‌شدهٔ نزدیک به آن را به تفکیک سال ببین.</p>
 <form id="finalForm" class="filters"><label>نمرهٔ کل نهایی<input name="final" inputmode="decimal" required placeholder="مثلاً ۹۰۰۰"></label><button>مقایسه</button></form><div id="finalResult"></div></section></div>`;
 $("#trendSource").value=trendSource;
 const show=()=>{const s=trendSubject;const pts=(home.series[s]?.points||[]).filter(p=>!trendSource||home.exams.find(e=>e.id===p.id)?.source===trendSource);
 $("#trendTabs").innerHTML=Object.entries(S).map(([k,l])=>`<button data-k="${k}" class="${k===s?"on":""}">${l}</button>`).join("");
 observer?.disconnect();
 if(!pts.length){$("#trendBody").innerHTML=empty("chart","برای این درس و منبع، درصدی ثبت نشده است.");return}
 const last=pts.at(-1).value,change=pts.length>1?last-pts.at(-2).value:null;
 $("#trendBody").innerHTML=`<div class="stats">${stat("آخرین درصد",pct(last))}${stat("تغییر نسبت به قبلی",change===null?"—":fmt(change),"واحد درصد")}${stat("بالاترین درصد",pct(Math.max(...pts.map(p=>p.value))))}</div><canvas class="chart" aria-label="روند درصد، اعداد در جدول زیر آمده‌اند"></canvas><details><summary>مقادیر نمودار · ${fmt(pts.length)} آزمون</summary><div class="tablebox"><table><thead><tr><th>تاریخ حل</th><th>آزمون</th><th>درصد</th></tr></thead><tbody>${pts.map(p=>`<tr><td>${digits(p.date)}</td><td><a href="#exam/${p.id}">${esc(p.label)}</a></td><td>${pct(p.value)}</td></tr>`).join("")}</tbody></table></div></details>`;
 const c=$(".chart");draw(c,pts);observer=new ResizeObserver(()=>draw(c,pts));observer.observe(c)};
 $("#trendSource").onchange=ev=>{trendSource=ev.target.value;show();trajectorySection()};$("#trendTabs").onclick=ev=>{if(ev.target.dataset.k){trendSubject=ev.target.dataset.k;show()}};show();trajectorySection();
 const ss=Object.entries(home.series).sort((a,b)=>a[1].last-b[1].last).slice(0,2);
 $("#localFocus").innerHTML=ss.length?ss.map(([s,t])=>`<div><b>${S[s]}</b> · آخرین درصد ${pct(t.last)} · میانگین ${pct(t.mean)} در ${fmt(t.n)} آزمون</div>`).join(""):"پس از ثبت اولین آزمون، این بخش تکمیل می‌شود.";
 const updateAI=(v)=>{$("#aiCards").innerHTML=v.state==="ready"?v.cards.map(card=>`<div><b>${S[card.subject]}</b> · ${esc(card.label)}</div>`).join(""):`<p class="help">${!home.ai?"تحلیل عددی فعال است. برای پیشنهاد مدل، کلید NVIDIA را در سرور تنظیم کن.":v.state==="error"?"پیشنهاد مدل دریافت نشد.":v.state==="queued"?"مدل در حال بررسی نتیجه‌هاست…":"در انتظار اولین نتیجه."}</p>`};updateAI(ins);
 if(ins.state==="queued"){const pollAI=async()=>{if(!$("#aiCards"))return;try{const newer=await api("home");if(!$("#aiCards"))return;if(newer.insight.state!=="queued"){home=newer;trendView()}else poll=setTimeout(pollAI,4000)}catch{if($("#aiCards"))poll=setTimeout(pollAI,7000)}};poll=setTimeout(pollAI,4000)}
 if($("#retryAI"))$("#retryAI").onclick=async()=>{try{await api("coach","POST");await route()}catch(e){notice(e.message)}};
 $("#finalForm").onsubmit=async ev=>{ev.preventDefault();const score=latin(ev.target.elements.final.value);if(!/^\d+(\.\d+)?$/.test(score)){notice("نمره را به صورت عدد وارد کن.");return}
 try{const r=await api("historical?score="+encodeURIComponent(score));$("#finalResult").innerHTML=(r.years.length?r.years.map(y=>`<div class="note">${digits(y.year)} · رتبهٔ کشوری ${fmt(y.low)} تا ${fmt(y.high)} · ${y.sources.map((url,i)=>`<a href="${esc(url)}" target="_blank" rel="noopener">منبع ${fmt(i+1)}</a>`).join("، ")}</div>`).join(""):"در این نمره، دادهٔ کافی برای مقایسهٔ سالانه نداریم.")+`<p class="help">${esc(r.note)}</p>`}catch(err){notice(err.message)}};
}
async function route(){
 const id=++routeId;const prior=sheet;
 clearInterval(interval);clearTimeout(poll);clearTimeout(saveLater);observer?.disconnect();sheet=null;
 if(prior?.dirty&&!prior.blocked)await enqueueSave(prior).catch(()=>{});
 if(id!==routeId)return;
 const path=(location.hash.slice(1)||"home").split("/");const [view,param]=path;
 $$("nav a").forEach(a=>a.classList.toggle("active",a.hash==="#"+(view==="exam"||view==="key"||view==="edit"?"history":view==="goals"?"home":view)));
 try{
 const [h,e,deck]=await Promise.all([api("home"),["exam","key","edit"].includes(view)?api("exams/"+encodeURIComponent(param)).then(exam=>({...exam,receivedAt:Date.now()})):Promise.resolve(null),view==="practice"?api("practice"):Promise.resolve(null)]);
 if(id!==routeId)return;home=h;window.scrollTo(0,0);
 if(view==="admin"){if(!h.isAdmin)throw Error("دسترسی مدیر لازم است.");await adminView(param,path[2],id)}else if(view==="notices")noticesView();else if(view==="goals")goalEditor();else if(view==="practice")practiceView(deck);else if(view==="edit"&&e?.mode==="manual")manualEditor(e);else if(view==="new")examForm(param==="manual"?"manual":"sheet");else if(view==="history")historyView();else if(view==="trends")trendView();
 else if(e){if(e.status==="active")await sheetView(e);else if(e.status==="graded"&&(view!=="key"||e.mode==="manual"))report(e);else review(e,view==="key")}else dashboard();
 }catch(err){if(id===routeId)main.innerHTML=`<section class="panel"><h2>دفتر باز نشد</h2><p>${esc(err.message)}</p><div class="actions"><button id="retryRoute">باز کردن دوباره</button><a class="button" href="#home">میز مطالعه</a></div></section>`;if($("#retryRoute"))$("#retryRoute").onclick=()=>boot()}
}
async function boot(){
 tg?.ready();tg?.expand();
 const navIcons={"#home":"leaf","#history":"grid","#practice":"book","#trends":"chart"};
 for(const link of $$("nav a"))if(!link.querySelector("svg"))link.insertAdjacentHTML("afterbegin",icon(navIcons[link.hash]));
 try{
 const loginBytes=new TextEncoder().encode(tg?.initData||"");
 const loginContext=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",loginBytes))).map(b=>b.toString(16).padStart(2,"0")).join("");
 let previous;try{previous=JSON.parse(sessionStorage.getItem("barg-session")||"null")}catch{}
 try{const auth=await api("login","POST",{initData:tg?.initData||""});token=auth.token;uid=auth.uid;try{sessionStorage.setItem("barg-session",JSON.stringify({...auth,loginContext}))}catch{}}
 catch(err){if(!previous||previous.loginContext!==loginContext)throw err;token=previous.token;uid=previous.uid;await api("home")}
 const direct=new URLSearchParams(location.search).get("exam");
 const launchHash=new URLSearchParams(location.hash.slice(1));
 if(!location.hash||Array.from(launchHash.keys()).some(k=>k.startsWith("tgWebApp"))){
    history.replaceState(null,"",direct?"#exam/"+encodeURIComponent(direct):"#home");
 }
 await route();
 }catch(err){main.innerHTML=`<section class="hero studyHero"><div class="heroText"><div class="kicker">دفتر شخصی کنکور تجربی</div><h1>دفتر آزمون پریا</h1><p>${esc(err.message)}</p></div>${art()}</section><div class="sectionhead"><button id="retryLogin">تلاش دوباره</button></div>`;$("#retryLogin").onclick=boot}
}
window.addEventListener("hashchange",()=>{if(token)route()});
window.addEventListener("online",()=>{if(sheet?.dirty)enqueueSave(sheet).catch(()=>{})});
document.addEventListener("visibilitychange",()=>{if(document.hidden&&sheet?.dirty){persist(sheet);enqueueSave(sheet).catch(()=>{})}});
boot();
