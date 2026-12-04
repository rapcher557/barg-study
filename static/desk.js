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
 main.innerHTML=intro("پنل مدیر","آزمون‌های ثبت‌شده در دفتر کاربران")+ `<form id="publish" class="panel stack"><label class="field">اطلاعیهٔ جدید<textarea required maxlength="1500"></textarea></label><button>انتشار در وب‌اپ</button></form><section class="panel"><h2>همهٔ آزمون‌ها · ${fmt(list.length)}</h2>${list.sort((a,b)=>b.created-a.created).map(e=>`<a class="examrow" href="#admin/${encodeURIComponent(e.owner)}/${encodeURIComponent(e.id)}"><div><strong>${esc(e.name)}</strong><small>${esc(e.owner)} · ${esc(e.source)} · ${digits(e.date)} · ${statusName[e.status]}</small></div></a>`).join("")||"هنوز آزمونی ثبت نشده است."}</section>`;
 const form=$("#publish");let requestId=crypto.randomUUID();
 form.onsubmit=async ev=>{ev.preventDefault();const button=form.querySelector("button");button.disabled=true;try{await api("admin/notices","POST",{text:form.querySelector("textarea").value,requestId});requestId=crypto.randomUUID();form.reset();notice("اطلاعیه منتشر شد.")}catch(err){notice(err.message)}finally{button.disabled=false}};
}
