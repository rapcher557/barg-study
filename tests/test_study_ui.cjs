const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { webcrypto } = require("node:crypto");

const elements=new Map();
class Element {
    constructor(){this.value="";this.innerHTML="";this.textContent="";this.disabled=false;this.isConnected=true;}
    querySelector(s){return query(s)}
}
function query(s){if(!elements.has(s))elements.set(s,new Element());return elements.get(s);}
const response=(body,status=200)=>({ok:status<300,status,json:async()=>body});
const ctx=vm.createContext({
    document:{querySelector:query,querySelectorAll:()=>[],addEventListener(){}},
    window:{addEventListener(){},scrollTo(){}},location:{hash:"",search:""},
    Intl,Date,URLSearchParams,TextEncoder,crypto:webcrypto,setTimeout,clearTimeout,clearInterval,
    sessionStorage:{getItem(){return null},setItem(){}},
});
function run(src){return vm.runInContext(src,ctx)}
function plain(value){return JSON.parse(JSON.stringify(value))}
for(const name of ["study.js","app.js"]){
    run(fs.readFileSync(path.join(__dirname,"../static",name),"utf8").replace(/boot\(\);\s*$/,""));
}
async function test(){
    ctx.exam={date:"1405/05/01",source:"ماز",cohort:{means:{bio:40}},result:{percentages:{bio:50},counts:{bio:{correct:4,wrong:2,blank:2}}}};
    run('home={series:{bio:{points:[{date:"1405/04/01",id:"a",value:30},{date:"1405/04/02",id:"b",value:98},{date:"1405/06/01",id:"a",value:100}]}},exams:[{source:"ماز",id:"a"},{source:"دیگر",id:"b"}]}');
    const card=run("personalPanel(exam)");
    for(const text of ["۳۰٪ (۱)","+۲۰","+۱۰","۶۶٫۶۷٪","۸٫۳۳","برای مرور بعدی"])assert.ok(card.includes(text),text);
    // Only the conflicting answer is resolved by the user's choice. Preserve other offline edits.
    const d={base:{1:1,2:1,3:1},answers:{1:3,2:2}},server={1:4,2:1,3:1,4:2};
    ctx.d=d;ctx.server=server;
    assert.deepEqual(plain(run("mergeDraft(d,server,false)")),{merged:{1:4,2:2,4:2},conflicts:1});
    assert.deepEqual(plain(run("mergeDraft(d,server,true)")),{merged:{1:3,2:2,4:2},conflicts:1});
    ctx.form={elements:Object.fromEntries(["bio","chem","physics","geo","math"].map((s,i)=>["p-"+s,{value:["۴۲٫۵٪","-۳۳٫۳۳","","۰","+.5"][i]}]))};
    assert.deepEqual(plain(run("readPercentages(form)")),{bio:42.5,chem:-33.33,geo:0,math:.5});
    // A Telegram launch fragment must not hide a link to a specific exam.
    ctx.location={hash:"#tgWebAppVersion=8.0&tgWebAppPlatform=ios",search:"?exam=a1b2"};
    ctx.history={replaceState(_,unused,h){ctx.location.hash=h}};
    ctx.fetch=async()=>response({token:"fixture",uid:"101"});
    run("route=async()=>{}");
    await run("boot()");
    assert.equal(ctx.location.hash,"#exam/a1b2");
    // Run the real review form handlers with browser-like form controls.
    ctx.deck={today:"2026-12-02",cards:[{exam:"abc",n:"12",name:"نمونه",date:"1405/09/03",subject:"bio",kind:"wrong",due:true,version:0,examRev:2,note:"",reason:"",next:""}]};
    run("practiceView(deck)");
    assert.match(query("#practiceCard").innerHTML,/سؤال ۱۲/);
    const form=query("form"), controls=[{value:"3"},{value:"time"},{value:"یادداشت"}];
    [controls.option,controls.reason,controls.note]=controls;form.elements=controls;
    const calls=[];let offline=true;
    ctx.fetch=async(url,params)=>{
        calls.push([url,JSON.parse(params.body)]);
        if(offline){offline=false;throw Error("offline")}
        return response({correct:2,hit:false,next:"2026-12-03"});
    };
    await form.onsubmit({preventDefault(){}});
    assert.match(query(".error").textContent,/offline/);
    await form.onsubmit({preventDefault(){}});
    assert.deepEqual(calls[0],calls[1]);
    assert.equal(calls[0][0],"/api/practice/abc/12");
    assert.equal(calls[0][1].option,3);
    assert.equal(ctx.deck.cards[0].due,false);
    assert.match(query("#practiceCard").innerHTML,/گزینهٔ درست ۲/);
    query("#practiceScope").value="later";query("#practiceScope").onchange();
    assert.match(query("#practiceCard").innerHTML,/یادداشت/);
    console.log("Passed: three-way merge, percent parsing, Telegram launch link, review/retry/future cards.");
}
test().catch(err=>{console.error(err);process.exitCode=1});
