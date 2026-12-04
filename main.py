import asyncio
from contextlib import asynccontextmanager, suppress
import hashlib
import hmac
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import time
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictInt
import settings
from ai import coach
from bot import Telegram
from historical import raw_rank, historical_rank
from identity import read_session, session, telegram_user
from pdfkeys import clean
from scoring import SUBJECTS, estimate, grade, questions, trends, trajectory
from store import Database, account
import practice
import backup

dbase = Database(settings.DATA)
key = hmac.digest(settings.TOKEN.encode() or os.urandom(32), b"pariya.session.v1", "sha256")
static = Path(__file__).resolve().parent/"static"

def fail(message,status=422):
    raise HTTPException(status, message)

def schedule_coach(user):
    version=user.get("generation",0)+1
    user.update(generation=version,insight={"state":"queued" if settings.NVIDIA else "offline","generation":version})

async def insights_worker():
    while True:
        job=None
        with dbase.transaction() as db:
            for uid,u in db["users"].items():
                if u["insight"].get("state") in {"queued","running"}:
                    job=uid,u.get("generation",0),list(u["exams"].values())
                    break
        if not job:
            await asyncio.sleep(1.5)
            continue
        with dbase.working():
            uid,v,exams=job
            series=trends(exams)
            by_id={e["id"]:e for e in exams}
            summary={}
            for s,values in series.items():
                exam=by_id[values["points"][-1]["id"]]
                summary[s]={k:values[k] for k in ("last","mean","change","best","n")}
                summary[s]["wrong"]=exam["result"].get("counts",{}).get(s,{}).get("wrong")
            try:
                cards=await asyncio.to_thread(coach,summary) if summary else []
                insight={"state":"ready","cards":cards,"model":settings.MODEL,"generation":v,"at":int(time.time())}
            except Exception:
                insight={"state":"error","generation":v}
            with dbase.transaction(True) as db:
                u=account(db,uid)
                if u.get("generation")==v:
                    u["insight"]=insight

@asynccontextmanager
async def lifespan(app):
    tasks=[]
    bot=None
    if settings.TOKEN:
        bot=Telegram(dbase)
        tasks += [asyncio.create_task(bot.poll()), asyncio.create_task(bot.work()), asyncio.create_task(bot.release_updates())]
    if settings.NVIDIA:
        tasks.append(asyncio.create_task(insights_worker()))
    yield
    for t in tasks:
        t.cancel()
    for t in tasks:
        with suppress(asyncio.CancelledError):
            await t
    if bot:
        await bot.client.aclose()

app=FastAPI(title="دفتر آزمون پریا",lifespan=lifespan,docs_url=None,redoc_url=None)

def who(req: Request):
    value=req.headers.get("authorization","").removeprefix("Bearer ")
    try:
        uid=read_session(value,key)
        if uid in settings.IDS or (settings.DEMO and uid=="demo"):
            return uid
    except (ValueError,TypeError):
        pass
    fail("دوباره از منوی بات وارد دفتر شو.",401)

class Login(BaseModel):
    initData: str = Field(default="",max_length=12000)

@app.post("/api/login")
def login(payload:Login,req:Request):
    uid=None
    if settings.DEMO and not payload.initData:
        try:
            # Both the peer and the Host must be loopback. Never use forwarding headers for trust.
            if ipaddress.ip_address(req.client.host).is_loopback and req.url.hostname in {"localhost","127.0.0.1","::1"}:
                uid="demo"
        except (ValueError,AttributeError):
            pass
    if not uid:
        try:
            uid=telegram_user(payload.initData,settings.TOKEN)
        except (ValueError,TypeError,KeyError,UnicodeError):
            fail("برای ورود، «دفتر پریا» را از منوی بات تلگرام باز کن.",401)
        if uid not in settings.IDS:
            fail("این حساب اجازهٔ ورود به دفتر را ندارد. شناسه‌ات را با /id در بات ببین.",403)
    with dbase.transaction(True) as db:
        account(db,uid)
    return {"token":session(uid,key),"uid":uid}

@app.get("/health")
def health():
    with dbase.transaction():
        pass
    return {"ok":True}

@app.middleware("http")
async def headers(req,call_next):
    response=await call_next(req)
    if req.url.path.startswith("/api/"):
        response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    return response

class Block(BaseModel):
    subject:str
    start:StrictInt = Field(ge=1,le=9999)
    count:StrictInt = Field(ge=1,le=500)

class NewExam(BaseModel):
    requestId:uuid.UUID
    singleSubject:Literal["bio","physics","chem","math","geo"]|None=None
    mode:Literal["manual","sheet"]
    name:str=Field(min_length=1,max_length=90)
    source:str=Field(min_length=1,max_length=45)
    date:str=Field(max_length=12)
    bookletDate:str=Field(default="",max_length=12)
    percentages:dict[str,float|None]=Field(default_factory=dict)
    minutes:StrictInt=Field(default=180,ge=1,le=720)
    blocks:list[Block]=Field(default_factory=list,max_length=5)

def jalali_date(value):
    value=clean(value).strip().replace("-","/")
    m=re.fullmatch(r"(1[34]\d\d)/(\d{1,2})/(\d{1,2})",value)
    if not m:
        fail("تاریخ شمسی را به شکل ۱۴۰۵/۰۹/۰۳ بنویس.")
    year,month,day=map(int,m.groups())
    # Jalali break-year algorithm: the 1300–1499 interval lies in the 1210–1635 block.
    leap=((year-1210+1)%33-1)%4==0 and (year-1210+1)%33!=0
    max_day=31 if month<=6 else 30 if month<12 or leap else 29
    if not 1<=month<=12 or not 1<=day<=max_day:
        fail("تاریخ شمسی معتبر نیست.")
    return f"{year:04}/{month:02}/{day:02}"

def get_exam(db,uid,eid):
    e=account(db,uid)["exams"].get(eid)
    if not e:
        fail("آزمون پیدا نشد.",404)
    return e

def finish_result(e):
    if e.get("singleSubject"):
        e["result"]["estimate"]=estimate(e["result"]["percentages"],single=True)
    e["result"]["historical"]=raw_rank(e["result"]["percentages"])

def manual_result(percentages):
    numbers=[v for v in percentages.values() if v is not None]
    if (not numbers or set(percentages)-SUBJECTS.keys() or
        any(not math.isfinite(x) or not -100/3-1e-8<=x<=100 for x in numbers)):
        fail("حداقل یک درصد در بازهٔ منفی ۳۳٫۳۳ تا ۱۰۰ وارد کن.")
    return {"percentages":percentages,"estimate":estimate(percentages)}

class ManualEdit(BaseModel):
    rev:StrictInt
    percentages:dict[str,float|None]=Field(max_length=5)

@app.put("/api/exams/{eid}/percentages")
def edit_percentages(eid:str,body:ManualEdit,uid=Depends(who)):
    with dbase.transaction(True) as db:
        u=account(db,uid)
        exam=get_exam(db,uid,eid)
        if exam["mode"]!="manual":
            fail("برای این آزمون، کلید پاسخ‌برگ را ویرایش کن.")
        if exam.get("singleSubject") and {s for s,p in body.percentages.items() if p is not None}!={exam["singleSubject"]}:
            fail("فقط درصد درس انتخاب‌شده را ثبت کن.")
        if body.percentages==exam["result"]["percentages"]:
            return {"rev":exam["rev"]}
        check_rev(exam,body.rev)
        exam.update(result=manual_result(body.percentages),rev=exam["rev"]+1)
        finish_result(exam)
        schedule_coach(u)
        return {"rev":exam["rev"]}

@app.post("/api/exams")
def add(body:NewExam,uid=Depends(who)):
    with dbase.transaction(True) as db:
        u=account(db,uid)
        previous=next((e for e in u["exams"].values() if e["requestId"]==str(body.requestId)),None)
        if previous:
            return {"id":previous["id"]}
        eid=uuid.uuid4().hex[:16]
        t=int(time.time())
        if not body.name.strip() or not body.source.strip():
            fail("نام و منبع آزمون را وارد کن.")
        e={"id":eid,"name":body.name.strip(),"source":body.source.strip(),"date":jalali_date(body.date),
           "bookletDate":jalali_date(body.bookletDate) if body.bookletDate.strip() else "",
           "mode":body.mode,"created":t,"rev":0,"requestId":str(body.requestId)}
        if body.singleSubject:
            subjects=({s for s,p in body.percentages.items() if p is not None} if body.mode=="manual" else {b.subject for b in body.blocks})
            if subjects!={body.singleSubject}:
                fail("درس آزمون و داده‌های ثبت‌شده باید یکسان باشند.")
            e["singleSubject"]=body.singleSubject
        if body.mode=="manual":
            e.update(status="graded",result=manual_result(body.percentages))
            finish_result(e)
            schedule_coach(u)
        else:
            ids=[b.subject for b in body.blocks]
            if not ids or set(ids)-SUBJECTS.keys() or len(set(ids))!=len(ids):
                fail("درس‌های پاسخ‌برگ را بررسی کن.")
            e["blocks"]=[b.model_dump() for b in body.blocks]
            ns=[n for n,s in questions(e)]
            if len(set(ns))!=len(ns) or len(ns)>500 or any(int(n)>9999 for n in ns):
                fail("شماره‌های سؤال باید یکتا باشند و مجموع سؤال‌ها حداکثر ۵۰۰ باشد.")
            e.update(status="active",answers={},minutes=body.minutes,deadline=t+body.minutes*60,
                     jobs=[],extracted={},key={})
        u["exams"][eid]=e
        return {"id":eid}

def short(e):
    row={k:e[k] for k in ["id","name","source","date","bookletDate","status","mode","created"]}
    row["singleSubject"]=e.get("singleSubject")
    if "result" in e:
        row["percentages"]=e["result"]["percentages"]
        row["estimate"]=e["result"]["estimate"]
    return row

@app.get("/api/home")
def home(uid=Depends(who)):
    with dbase.transaction() as db:
        u=account(db,uid)
        exams=sorted(u["exams"].values(),key=lambda e:(e["date"],e["created"]),reverse=True)
        return {"isAdmin":uid==settings.ADMIN_ID,"notices":db.get("notices",[])[-30:][::-1],"exams":[short(e) for e in exams],"series":trends(exams),"insight":u["insight"],
                "subjects":SUBJECTS,"ai":bool(settings.NVIDIA),"demo":settings.DEMO,
                "goals":u.get("goals",{}),"goalVersion":u.get("goalVersion",0),
                "reviewDue":practice.due_count(u,practice.today())}

def admin(uid=Depends(who)):
    if not settings.ADMIN_ID or uid!=settings.ADMIN_ID:
        fail("این بخش مخصوص مدیر است.",403)
    return uid

@app.get("/api/admin/backup")
def full_backup(uid=Depends(admin)):
    return JSONResponse(backup.export(dbase),headers={"Content-Disposition":"attachment; filename=pariya-full.json"})

@app.post("/api/admin/restore/preview")
async def preview_restore(req:Request,uid=Depends(admin)):
    try:
        return await asyncio.to_thread(backup.stage,dbase,await req.body())
    except ValueError as err:
        fail(str(err))

class RestoreConfirm(BaseModel):
    token:str=Field(min_length=32,max_length=32)

@app.post("/api/admin/restore/confirm")
async def confirm_restore(body:RestoreConfirm,uid=Depends(admin)):
    try:
        backup.restore(dbase,body.token)
    except ValueError as err:
        fail(str(err),409)
    return {"ok":True}

@app.get("/api/admin/exams")
def admin_exams(uid=Depends(admin)):
    with dbase.transaction() as db:
        return [{"owner":owner,**short(e)} for owner,u in db["users"].items() for e in u["exams"].values()]

@app.get("/api/admin/exams/{owner}/{eid}")
def admin_exam(owner:str,eid:str,uid=Depends(admin)):
    data=detail(eid,owner)
    return data

class Notice(BaseModel):
    text:str=Field(min_length=1,max_length=1500)
    requestId:uuid.UUID

@app.post("/api/admin/notices")
def post_notice(body:Notice,uid=Depends(admin)):
    message=body.text.strip()
    if not message:
        fail("متن اطلاعیه را وارد کن.")
    with dbase.transaction(True) as db:
        notices=db.setdefault("notices",[])
        if not any(n["id"]==str(body.requestId) for n in notices):
            notices.append({"id":str(body.requestId),"text":message,"at":int(time.time())})
    return {"ok":True}

class CohortEdit(BaseModel):
    rev: StrictInt
    scope: Literal["کشوری","منطقه","استان","شهر","مدرسه","سایر"]
    rank: StrictInt | None = Field(default=None,ge=1)
    population: StrictInt | None = Field(default=None,ge=1)
    taraz: float | None = Field(default=None,allow_inf_nan=False)
    subjectSD: float | None = Field(default=None,gt=0,le=100,allow_inf_nan=False)
    means: dict[str,float] = Field(default_factory=dict,max_length=5)

@app.put("/api/exams/{eid}/cohort")
def save_cohort(eid:str,body:CohortEdit,uid=Depends(who)):
    with dbase.transaction(True) as db:
        exam=get_exam(db,uid,eid)
        if exam["status"]!="graded":
            fail("ابتدا آزمون را تصحیح کن.")
        check_rev(exam,body.rev)
        if body.rank and body.population and body.rank>body.population:
            fail("رتبه از جمعیت همان گروه بزرگ‌تر است.")
        if any(s not in SUBJECTS or not math.isfinite(v) or not -33.34<=v<=100 for s,v in body.means.items()):
            fail("میانگین درس را به درصد وارد کن.")
        if body.subjectSD is not None and exam.get("singleSubject") not in body.means:
            fail("میانگین همان درس را همراه انحراف معیار وارد کن.")
        exam["cohort"]=body.model_dump(exclude={"rev"})
        exam["rev"]+=1
        return {"rev":exam["rev"]}

@app.get("/api/exams/{eid}")
def detail(eid:str,uid=Depends(who)):
    with dbase.transaction() as db:
        e=get_exam(db,uid,eid)
        return {**e,"serverTime":int(time.time()),"uploads":[{k:j.get(k) for k in ("name","status","warning","pages","detected")} |
                {"processed":len(j["done"])} for jid in e.get("jobs",[]) if (j:=db["jobs"].get(jid))]}

class Answers(BaseModel):
    rev:StrictInt
    answers:dict[str,StrictInt]=Field(max_length=500)

def check_rev(e,rev):
    if e["rev"]!=rev:
        fail("نسخهٔ دیگری از پاسخ‌برگ تغییر کرده؛ صفحه را دوباره باز کن.",409)

def save_sheet(e,body):
    check_rev(e,body.rev)
    if e["status"]!="active":
        fail("پاسخ‌برگ قبلاً تحویل شده.",409)
    allowed={n for n,_ in questions(e)}
    if set(body.answers)-allowed or any(v not in (1,2,3,4) for v in body.answers.values()):
        fail("گزینه یا شمارهٔ سؤال معتبر نیست.")
    e.update(answers=body.answers,rev=e["rev"]+1)

@app.put("/api/exams/{eid}/answers")
def answers(eid:str,body:Answers,uid=Depends(who)):
    with dbase.transaction(True) as db:
        e=get_exam(db,uid,eid)
        save_sheet(e,body)
        return {"rev":e["rev"]}

@app.post("/api/exams/{eid}/submit")
def submit(eid:str,body:Answers,uid=Depends(who)):
    with dbase.transaction(True) as db:
        e=get_exam(db,uid,eid)
        if e["status"]!="active" and e.get("answers")==body.answers:
            return {"rev":e["rev"]}
        save_sheet(e,body)
        e.update(status="waiting",submitted=int(time.time()))
        return {"rev":e["rev"]}

class Confirm(BaseModel):
    rev:StrictInt
    key:dict[str,StrictInt]=Field(max_length=500)

@app.post("/api/exams/{eid}/key")
def confirm(eid:str,body:Confirm,uid=Depends(who)):
    with dbase.transaction(True) as db:
        u=account(db,uid)
        e=get_exam(db,uid,eid)
        if e["mode"]!="sheet" or e["status"]=="active" or any(db["jobs"][j]["status"] in {"running","queued"} for j in e["jobs"]):
            fail("ابتدا پاسخ‌برگ را تحویل بده و منتظر پایان پردازش فایل بمان.",409)
        if e["status"]=="graded" and e["key"]==body.key and e["rev"]==body.rev+1:
            return {"ok":True}
        check_rev(e,body.rev)
        if set(body.key)!={n for n,s in questions(e)} or any(v not in (0,1,2,3,4) for v in body.key.values()):
            fail("برای هر سؤال یک گزینه یا «حذف از تصحیح» را انتخاب کن.")
        # A reviewed option becomes obsolete when the confirmed key changes.
        if "practice" in e:
            e["practice"]={n:entry for n,entry in e["practice"].items() if e["key"].get(n)==body.key.get(n)}
        e.update(keyRevision=e["rev"]+1,key=body.key,rev=e["rev"]+1,status="graded",confirmed=int(time.time()),result=grade(e,body.key))
        finish_result(e)
        schedule_coach(u)
        return {"ok":True}

@app.post("/api/coach")
def update_coach(uid=Depends(who)):
    with dbase.transaction(True) as db:
        u=account(db,uid)
        if settings.NVIDIA and u.get("insight",{}).get("state")!="queued":
            schedule_coach(u)
    return {"ok":True}

class Goals(BaseModel):
    version:StrictInt
    values:dict[str,StrictInt]=Field(max_length=5)

@app.put("/api/goals")
def set_goals(body:Goals,uid=Depends(who)):
    if set(body.values)-SUBJECTS.keys() or any(not 0<=value<=100 for value in body.values.values()):
        fail("هدف هر درس باید عدد صحیحی از صفر تا صد باشد.")
    with dbase.transaction(True) as db:
        u=account(db,uid)
        version=u.get("goalVersion",0)
        if body.version!=version:
            if u.get("goals",{})==body.values:
                return {"version":version}
            fail("هدف‌ها در دستگاه دیگری تغییر کرده‌اند. صفحه را دوباره باز کن.",409)
        u.update(goals=body.values,goalVersion=version+1)
        return {"version":version+1}

@app.get("/api/practice")
def review_cards(uid=Depends(who)):
    with dbase.transaction() as db:
        day=practice.today()
        return {"today":day.isoformat(),"cards":practice.cards(account(db,uid),day)}

class Attempt(BaseModel):
    requestId:uuid.UUID
    examRev:StrictInt
    version:StrictInt
    option:StrictInt=Field(ge=1,le=4)
    reason:Literal["","concept","careless","time","recall"]=""
    note:str=Field(default="",max_length=280)

@app.post("/api/practice/{eid}/{number}")
def practice_answer(eid:str,number:str,body:Attempt,uid=Depends(who)):
    with dbase.transaction(True) as db:
        exam=get_exam(db,uid,eid)
        try:
            return practice.record_attempt(exam,number,body,practice.today())
        except ValueError as err:
            fail(str(err),409)

@app.get("/api/historical")
def compare_final(score:float,uid=Depends(who)):
    return historical_rank(score)

@app.get("/api/trajectory")
def trajectory_view(source:str="",uid=Depends(who)):
    with dbase.transaction() as db:
        exams=account(db,uid)["exams"].values()
        return trajectory([e for e in exams if not source or e["source"]==source])

@app.get("/")
def index():
    if settings.DEMO:
        markup=(static/"index.html").read_text(encoding="utf-8")
        return HTMLResponse(markup.replace('<script src="https://telegram.org/js/telegram-web-app.js" defer></script>',""),headers={"Cache-Control":"no-cache"})
    return FileResponse(static/"index.html",headers={"Cache-Control":"no-cache"})

app.mount("/static",StaticFiles(directory=static),name="assets")
