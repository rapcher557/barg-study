"use strict";

const reasonNames = {concept:"مفهوم را بلد نبودم", careless:"بی‌دقتی کردم", time:"وقت کم آوردم", recall:"فراموش کرده بودم"};
const reviewFilters = {subject:"", scope:"due"};

function goalRows() {
    return Object.entries(S).map(([s,label]) => {
        const last=home.series[s]?.last, goal=home.goals?.[s];
        const left=goal==null||last==null ? null : Math.max(0,goal-last);
        const summary=goal==null ? "هدف تعیین نشده" : last==null ? "در انتظار اولین درصد" : left>0 ? fmt(left)+" واحد تا هدف" : "به هدف رسیدی";
        return `<li class="goalRow"><div class="goalLabels"><strong>${label}</strong><span>${summary}</span></div>
        <div class="goalTrack" aria-hidden="true"><i style="width:${Math.max(0,last||0)}%"></i>${goal==null?"":`<b style="inset-inline-start:clamp(0px, ${goal}%, calc(100% - 3px))"></b>`}</div>
        <small>آخرین درصد ${pct(last)}<span>هدف ${pct(goal)}</span></small></li>`;
    }).join("");
}

function focusPanel() {
    const n=home.reviewDue || 0;
    return `<section class="focusPanel"><div class="focusMark" aria-hidden="true">${icon("book")}</div>
       <div><h2>دفتر مرور پریا</h2><p>${n?fmt(n)+" سؤال غلط یا نزده آمادهٔ حل دوباره است.":"پس از تصحیح، سؤال‌های غلط و نزده برای حل دوباره اینجا جمع می‌شوند."}</p></div>
       <a class="button" href="#practice">${n?"مرور امروز":"باز کردن دفتر مرور"} ←</a></section>`;
}

function goalPanel() {
    return `<section class="panel goalsCard"><div class="sectionhead"><div><p class="kicker">درصد خام درس‌ها</p><h2>هدف‌های من</h2></div>
       <a href="#goals">تنظیم هدف ←</a></div><ul class="goalList">${goalRows()}</ul></section>`;
}

function goalEditor() {
    main.innerHTML=intro("هدف‌های پریا","برای هر درسی که می‌خواهی پیگیری کنی، درصد دلخواهت در آزمون بعدی را بنویس. کادر خالی یعنی فعلاً هدفی نداری.")+
      `<form id="goalForm" class="panel stack"><div class="goalInputs">${Object.entries(S).map(([s,l])=>`<label class="goalField"><strong>${l}</strong><small>آخرین درصد ${pct(home.series[s]?.last)}</small>
        <input aria-label="هدف ${l}" name="${s}" inputmode="numeric" dir="ltr" value="${digits(home.goals?.[s])}" placeholder="۰ تا ۱۰۰"></label>`).join("")}</div>
        <div class="actions"><button class="primary">ذخیرهٔ هدف‌ها</button><a class="button" href="#home">بازگشت</a></div><p class="error" role="alert"></p></form>`;
    const form=$("#goalForm");
    form.onsubmit=async ev=>{
        ev.preventDefault();
        const button=$("button",form), values={};
        button.disabled=true;
        try {
            for(const s of Object.keys(S)) {
                const v=latin(form.elements[s].value);
                if(v==="")continue;
                if(!/^\d{1,3}$/.test(v)||Number(v)>100)throw Error("برای "+S[s]+" عدد صحیح صفر تا صد وارد کن.");
                values[s]=Number(v);
            }
            await api("goals","PUT",{values,version:home.goalVersion});
            notice("هدف‌ها ذخیره شدند."); if(form.isConnected)location.hash="home";
        } catch(err) { $(".error",form).textContent=err.message; }
        finally {button.disabled=false}
    };
}

function localDay(iso) {
    return new Intl.DateTimeFormat("fa-IR",{timeZone:"Asia/Tehran",day:"numeric",month:"long",year:"numeric"}).format(new Date(iso+"T12:00:00Z"));
}

function practiceView(data) {
    const cards=data.cards;
    main.innerHTML=intro("دفتر مرور پریا","دفترچهٔ سؤال را باز کن و بدون نگاه به کلید، سؤال را دوباره حل کن.")+
      `<div class="practiceTop"><div><p class="kicker">نوبت مرور · ${localDay(data.today)}</p><h2>${fmt(cards.filter(c=>c.due).length)} سؤال برای امروز</h2></div>
        <div class="focusMark">${icon("book")}</div></div><section class="panel stack"><div class="filters">
        <label>درس <select id="practiceSubject"><option value="">همهٔ درس‌ها</option>${Object.entries(S).map(([s,l])=>`<option value="${s}">${l}</option>`).join("")}</select></label>
        <label>زمان مرور <select id="practiceScope"><option value="due">آمادهٔ مرور</option><option value="later">نوبت‌های آینده</option></select></label></div>
        <div id="practiceCard" aria-live="polite"></div></section>`;
    const pane=$("#practiceCard"),subject=$("#practiceSubject"),scope=$("#practiceScope");
    subject.value=reviewFilters.subject;scope.value=reviewFilters.scope;
    let offset=0;
    function drawCard() {
        const upcoming=scope.value==="later";
        const selected=cards.filter(c=>(!subject.value||c.subject===subject.value)&&c.due!==upcoming);
        if(!selected.length){
            pane.innerHTML=empty("leaf",upcoming?"مروری برای این انتخاب زمان‌بندی نشده است.":cards.length?"مرور امروز برای این انتخاب تمام شده است.":"بعد از اولین پاسخ‌برگ تصحیح‌شده، سؤال‌های غلط و نزده اینجا می‌آیند.");
            return;
        }
        if(upcoming) {
            pane.innerHTML=selected.map(c=>`<div class="futureRow"><div><strong>${S[c.subject]} · سؤال ${fmt(c.n)}</strong><small>${esc(c.name)} · ${c.reason?reasonNames[c.reason]:"مرور مجدد"}</small>${c.note?`<p>${esc(c.note)}</p>`:""}</div><span class="chip">${localDay(c.next)}</span></div>`).join("");
            return;
        }
        const c=selected[offset%selected.length];
        pane.innerHTML=`<form class="reviewCard"><div class="legend"><span class="chip">${S[c.subject]}</span><span>${c.kind==="blank"?"نزده در آزمون":"غلط در آزمون"}</span></div>
          <div class="reviewTitle"><div><h2>سؤال ${fmt(c.n)}</h2><p>${esc(c.name)} · ${digits(c.date)}</p></div>
          ${selected.length>1?'<button type="button" class="textbtn" data-skip>سؤال بعدی ←</button>':""}</div>
          <fieldset class="retryChoices"><legend>این بار کدام گزینه را انتخاب می‌کنی؟</legend>
          ${[1,2,3,4].map(v=>`<label><input required name="option" type="radio" value="${v}"><span>${fmt(v)}</span></label>`).join("")}</fieldset>
          <details class="reflection" ${c.reason||c.note?"open":""}><summary>علت اشتباه و یادداشت من</summary>
          <label class="field">علت <select name="reason"><option value="">انتخاب نکرده‌ام</option>${Object.entries(reasonNames).map(([v,l])=>`<option value="${v}" ${c.reason===v?"selected":""}>${l}</option>`).join("")}</select></label>
          <label class="field">یادداشت کوتاه <textarea maxlength="280" name="note" rows="2" placeholder="دفعهٔ بعد به چه چیزی دقت کنم؟">${esc(c.note)}</textarea></label></details>
          <div class="actions"><button class="primary" type="submit">بررسی پاسخ و ثبت مرور</button></div><p class="error" role="alert"></p></form>`;
        const form=$("form",pane),skip=$("[data-skip]",form);
        if(skip)skip.onclick=()=>{offset++;drawCard()};
        let pending=null;
        form.onsubmit=async ev=>{
            ev.preventDefault();
            const btn=$('[type="submit"]',form);
            if(btn.disabled)return;
            pending??={requestId:crypto.randomUUID(),examRev:c.examRev,version:c.version,
                option:Number(form.elements.option.value),reason:form.elements.reason.value,note:form.elements.note.value};
            btn.disabled=true;
            const controls=[...form.elements,scope,subject].filter(el=>el!==btn);
            controls.forEach(el=>el.disabled=true);
            try {
                const result=await api("practice/"+c.exam+"/"+c.n,"POST",pending);
                if(!form.isConnected)return;
                c.due=false;c.next=result.next;c.reason=pending.reason;c.note=pending.note;
                const count=cards.filter(v=>v.due).length;
                $(".practiceTop h2").textContent=fmt(count)+" سؤال برای امروز";
                pane.innerHTML=`<div class="feedback ${result.hit?"hit":"miss"}"><h3>${result.hit?"درست حل کردی.":"گزینهٔ درست "+fmt(result.correct)+" بود."}</h3>
                    <p>انتخاب تو ${fmt(pending.option)} · مرور بعدی ${localDay(result.next)}</p>
                    <button class="primary" id="nextCard">ادامهٔ مرور ←</button></div>`;
                $("#nextCard").onclick=drawCard;
            } catch(err) {
                if(!form.isConnected)return;
                $(".error",form).textContent=err.message;
                if(err.status===409){btn.textContent="تازه‌سازی کارت‌ها";btn.type="button";btn.onclick=()=>route()}
                else{btn.textContent="ارسال دوبارهٔ همین پاسخ"}
            } finally {btn.disabled=false;scope.disabled=false;subject.disabled=false}
        };
    }
    function filter(){reviewFilters.subject=subject.value;reviewFilters.scope=scope.value;offset=0;drawCard()}
    scope.onchange=filter;subject.onchange=filter;drawCard();
}

function manualEditor(exam) {
    main.innerHTML=intro("اصلاح درصدها",esc(exam.name))+
        `<form id="editManual" class="panel stack"><div class="subjectgrid">${Object.entries(S).filter(([s])=>!exam.singleSubject||s===exam.singleSubject).map(([s,l])=>`<label class="field">${l}<input name="p-${s}" dir="ltr" value="${digits(exam.result.percentages[s])}" placeholder="در این آزمون نبود"></label>`).join("")}</div>
        <p class="help">با ذخیره، همین کارنامه و روند پیشرفت از نو محاسبه می‌شوند.</p><div class="actions"><button class="primary">ذخیرهٔ اصلاحات</button><a class="button" href="#exam/${exam.id}">انصراف</a></div><p role="alert" class="error"></p></form>`;
    const form=$("#editManual");
    form.onsubmit=async ev=>{ev.preventDefault();const button=$("button",form);button.disabled=true;
        try {const percentages=readPercentages(form,exam.singleSubject);await api("exams/"+exam.id+"/percentages","PUT",{rev:exam.rev,percentages});
            if(form.isConnected)location.hash="exam/"+exam.id;
        }catch(err){$(".error",form).textContent=err.message;button.disabled=false}
    };
}
