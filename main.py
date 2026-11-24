import asyncio
from contextlib import asynccontextmanager, suppress
import hashlib
import hmac
import ipaddress
import json
import logging
import math
import os
from pathlib import Path
import re
import time
import uuid
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictInt
import settings
from ai import coach
from bot import Telegram
from historical import raw_rank, historical_rank
from identity import read_session, session, telegram_user
from pdfkeys import clean
from scoring import SUBJECTS, estimate, grade, questions, trends, trajectory
from store import Database, account, personal_backup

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
    if settings.TOKEN and settings.PUBLIC.startswith("https://"):
        bot=Telegram(dbase)
        tasks += [asyncio.create_task(bot.poll()), asyncio.create_task(bot.work())]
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
    e["result"]["historical"]=raw_rank(e["result"]["percentages"])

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
        if body.mode=="manual":
            p=body.percentages
            if not p or set(p)-SUBJECTS.keys() or not any(v is not None for v in p.values()) or any(
                    x is not None and (not math.isfinite(x) or not -100/3-1e-8<=x<=100) for x in p.values()):
                fail("حداقل یک درصد در بازهٔ منفی ۳۳٫۳۳ تا ۱۰۰ وارد کن.")
            e.update(status="graded",result={"percentages":p,"estimate":estimate(p)})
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
    if "result" in e:
        row["percentages"]=e["result"]["percentages"]
        row["estimate"]=e["result"]["estimate"]
    return row

@app.get("/api/home")
def home(uid=Depends(who)):
    with dbase.transaction() as db:
        u=account(db,uid)
        exams=sorted(u["exams"].values(),key=lambda e:(e["date"],e["created"]),reverse=True)
        return {"exams":[short(e) for e in exams],"series":trends(exams),"insight":u["insight"],
                "subjects":SUBJECTS,"ai":bool(settings.NVIDIA),"demo":settings.DEMO}

@app.get("/api/exams/{eid}")
def detail(eid:str,uid=Depends(who)):
    with dbase.transaction() as db:
        e=get_exam(db,uid,eid)
        return {**e,"serverTime":int(time.time()),"uploads":[{k:j.get(k) for k in ("name","status","warning","pages")} |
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
        check_rev(e,body.rev)
        if set(body.key)!={n for n,s in questions(e)} or any(v not in (0,1,2,3,4) for v in body.key.values()):
            fail("برای هر سؤال یک گزینه یا «حذف از تصحیح» را انتخاب کن.")
        e.update(key=body.key,rev=e["rev"]+1,status="graded",confirmed=int(time.time()),result=grade(e,body.key))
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

@app.get("/api/historical")
def compare_final(score:float,uid=Depends(who)):
    return historical_rank(score)

@app.get("/api/trajectory")
def trajectory_view(source:str="",uid=Depends(who)):
    with dbase.transaction() as db:
        exams=account(db,uid)["exams"].values()
        return trajectory([e for e in exams if not source or e["source"]==source])

@app.get("/api/export")
def export(uid=Depends(who)):
    with dbase.transaction() as db:
        return JSONResponse(personal_backup(db,uid),headers={"Content-Disposition":"attachment; filename=pariya.json"})

@app.get("/")
def index():
    return FileResponse(static/"index.html",headers={"Cache-Control":"no-cache"})

app.mount("/static",StaticFiles(directory=static),name="assets")
