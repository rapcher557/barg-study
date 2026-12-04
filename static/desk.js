"use strict";
(function setupTheme(){
 const root=document.documentElement, button=document.querySelector("#themeSwitch");
 let preference;
 try{preference=localStorage.getItem("barg-theme")}catch{}
 function apply(value){
   root.dataset.theme=value;
   const dark=value==="dark";
   button.textContent=dark?"☀ روشن":"☾ تیره";
   button.setAttribute("aria-pressed",String(dark));
   document.querySelector('meta[name="theme-color"]').content=dark?"#121d19":"#f6f5ee";
 }
 apply(preference||window.Telegram?.WebApp?.colorScheme||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"));
 button.onclick=()=>{apply(root.dataset.theme==="dark"?"light":"dark");try{localStorage.setItem("barg-theme",root.dataset.theme)}catch{}};
})();
function noticesView(){
 main.innerHTML=intro("اطلاعیه‌ها")+((home.notices||[]).map(n=>`<article class="panel"><small>${new Date(n.at*1000).toLocaleDateString("fa-IR")}</small><p class="noticeText">${esc(n.text)}</p></article>`).join("")||empty("book","هنوز اطلاعیه‌ای منتشر نشده است."));
}
async function adminView(owner,eid,ticket){
 if(owner&&eid){
   const e=await api("admin/exams/"+encodeURIComponent(owner)+"/"+encodeURIComponent(eid));
   if(ticket!==routeId)return;
   const p=e.result?.percentages||{};
   main.innerHTML=intro("رصد آزمون",esc(e.name))+`<div class="stack"><a href="#admin">بازگشت به پنل</a><section class="panel"><p>${esc(owner)} · ${esc(e.source)} · ${digits(e.date)} · ${statusName[e.status]} · ${e.singleSubject?S[e.singleSubject]:"چنددرسی"}</p><p>${e.minutes?fmt(e.minutes)+" دقیقه · ":""}${e.mode==="manual"?"ثبت درصد":"پاسخ‌برگ زمان‌دار"}</p>${Object.entries(p).map(([s,v])=>`<p>${S[s]} · ${pct(v)}</p>`).join("")}${e.result?.estimate?stat("تراز تمرینی",fmt(e.result.estimate.taraz)):""}</section>
   ${e.blocks?`<section class="panel"><h2>ریز سؤال‌ها</h2><div class="tablebox"><table><tr><th>شماره</th><th>درس</th><th>پاسخ</th><th>کلید</th></tr>${entries(e).map(({n,s})=>`<tr><td>${fmt(n)}</td><td>${S[s]}</td><td>${fmt(e.answers?.[n])}</td><td>${fmt(e.key?.[n])}</td></tr>`).join("")}</table></div></section>`:""}
   <details class="panel"><summary>تمام جزئیات ثبت‌شدهٔ آزمون و پردازش کلید</summary><pre dir="ltr">${esc(JSON.stringify(e,null,2))}</pre></details></div>`;
   return;
 }
 const list=await api("admin/exams");if(ticket!==routeId)return;
 main.innerHTML=intro("پنل مدیر","آزمون‌های ثبت‌شده در دفتر کاربران")+ `<section class="panel stack"><h2>پشتیبان و انتقال سامانه</h2><p>فایل کامل را روی دستگاه خود نگه دار. روی سرور جدید همین فایل را بارگذاری کن یا در چت خصوصی برای بات بفرست.</p><div class="actions"><button id="backupDownload">دریافت پشتیبان کامل JSON</button></div><label class="field">انتخاب پشتیبان برای بازیابی<input id="restoreFile" type="file" accept=".json,application/json"></label><p id="restoreInfo" role="status"></p><button id="restoreCommit" hidden>بازیابی این نسخه</button></section><form id="publish" class="panel stack"><label class="field">اطلاعیهٔ جدید<textarea required maxlength="1500"></textarea></label><button>انتشار در وب‌اپ</button></form><section class="panel"><h2>همهٔ آزمون‌ها · ${fmt(list.length)}</h2>${list.sort((a,b)=>b.created-a.created).map(e=>`<a class="examrow" href="#admin/${encodeURIComponent(e.owner)}/${encodeURIComponent(e.id)}"><div><strong>${esc(e.name)}</strong><small>${esc(e.owner)} · ${esc(e.source)} · ${digits(e.date)} · ${statusName[e.status]}</small></div></a>`).join("")||"هنوز آزمونی ثبت نشده است."}</section>`;
 bindBackup();
 const form=$("#publish");let requestId=crypto.randomUUID();
 form.onsubmit=async ev=>{ev.preventDefault();const button=form.querySelector("button");button.disabled=true;try{await api("admin/notices","POST",{text:form.querySelector("textarea").value,requestId});requestId=crypto.randomUUID();form.reset();notice("اطلاعیه منتشر شد.")}catch(err){notice(err.message)}finally{button.disabled=false}};
}

function bindBackup(){
 const download=$("#backupDownload"),file=$("#restoreFile"),info=$("#restoreInfo"),commit=$("#restoreCommit");
 let preview=null;
 download.onclick=async()=>{
   download.disabled=true;
   try{
     const response=await fetch("/api/admin/backup",{headers:{Authorization:"Bearer "+token},cache:"no-store"});
     if(!response.ok)throw Error("دریافت نسخه ناموفق بود.");
     const url=URL.createObjectURL(await response.blob()),a=document.createElement("a");
     a.href=url;a.download="pariya-full-"+new Date().toISOString().replace(/[:.]/g,"-")+".json";document.body.append(a);a.click();a.remove();
     setTimeout(()=>URL.revokeObjectURL(url),60000);info.textContent="اگر تلگرام دانلود را باز نکرد، دستور /backup را در چت بات بفرست.";
   }catch(err){info.textContent=err.message}finally{download.disabled=false}
 };
 file.onchange=async()=>{
   preview=null;commit.hidden=true;
   const source=file.files[0];if(!source)return;
   file.disabled=true;info.textContent="در حال اعتبارسنجی…";
   try{
     const response=await fetch("/api/admin/restore/preview",{method:"POST",headers:{Authorization:"Bearer "+token,"Content-Type":"application/json"},body:source});
     const data=await response.json();if(!response.ok)throw Error(data.detail||"بررسی فایل ناموفق بود.");
     preview=data;info.textContent=fmt(data.users)+" کاربر · "+fmt(data.exams)+" آزمون · "+fmt(data.jobs)+" پردازش · "+fmt(data.notices)+" اطلاعیه";commit.hidden=false;
   }catch(err){info.textContent=err.message}finally{file.disabled=false}
 };
 commit.onclick=async()=>{
   if(!preview||!await ask("کل سامانه بازیابی شود؟","اطلاعات فعلی Volume با اطلاعات همین فایل جایگزین می‌شود.","تأیید جایگزینی"))return;
   commit.disabled=true;file.disabled=true;
   try{await api("admin/restore/confirm","POST",{token:preview.token});notice("بازیابی کامل شد.");await route()}
   catch(err){info.textContent=err.message}finally{commit.disabled=false;file.disabled=false}
 };
}
