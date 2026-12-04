import asyncio
import logging
import json
import os
import tempfile
import time
import uuid
from pathlib import Path
import httpx
import settings
from pdfkeys import extract
from scoring import questions
from store import account
import backup

log = logging.getLogger("uvicorn.error")
PENDING = {"waiting","review"}
class TelegramError(RuntimeError):
    def __init__(self, method, code, retry_after=4):
        super().__init__(f"Telegram {method} {code}")
        self.code=code
        self.retry_after=retry_after

class Telegram:
    def __init__(self, db):
        self.db=db
        self.base=f"{settings.TELEGRAM}/bot{settings.TOKEN}/"
        self.client=httpx.AsyncClient(timeout=45)

    async def call(self, method, **data):
        resp=await self.client.post(self.base+method,json=data)
        obj=resp.json()
        if not obj.get("ok"):
            raise TelegramError(method,obj.get("error_code",resp.status_code),obj.get("parameters",{}).get("retry_after",4))
        return obj["result"]

    def launch_button(self, eid=""):
        if not settings.PUBLIC:
            return {"inline_keyboard":[]}
        return {"inline_keyboard":[[{"text":"باز کردن دفتر پریا", "web_app":{"url":settings.PUBLIC+("/?exam="+eid if eid else "/")}}]]}

    async def say(self, uid, message, **kw):
        if kw.get("reply_markup")=={"inline_keyboard":[]}:
            kw.pop("reply_markup")
            message+="\nمینی‌اپ را از پروفایل بات باز کن."
        return await self.call("sendMessage",chat_id=uid,text=message,**kw)

    async def choices(self, uid, file_ref="", page=0):
        with self.db.transaction() as db:
            exams=[e for e in account(db,uid)["exams"].values() if e["status"] in PENDING]
        exams.sort(key=lambda e:e["created"],reverse=True)
        if not exams:
            return await self.say(uid,"ابتدا پاسخ‌برگ را در وب‌اپ تحویل بده، سپس عکس یا PDF را بفرست.",reply_markup=self.launch_button())
        prefix = file_ref or "new"
        rows=[[{"text":f"{e['name']} · {e['date']}", "callback_data":f"e:{prefix}:{e['id']}"}] for e in exams[page:page+8]]
        if page+8<len(exams):
            rows.append([{"text":"آزمون‌های بعدی", "callback_data":f"p:{prefix}:{page+8}"}])
        await self.say(uid,"این دفترچه پاسخ مربوط به کدام آزمون است؟",reply_markup={"inline_keyboard":rows})

    async def enqueue(self, uid, key, eid):
        with self.db.transaction(True) as db:
            u=account(db,uid)
            f=u.setdefault("files",{}).get(key)
            e=u["exams"].get(eid)
            if not f or not e or e["status"] not in PENDING:
                return "این انتخاب دیگر فعال نیست. دوباره فایل را بفرست."
            if f.get("used"):
                return "این فایل قبلاً برای آزمون انتخاب شده است."
            group = f.get("group")
            batch = [item for item in u["files"].values() if item is f or (group and item.get("group")==group)]
            if any(item.get("exam",eid)!=eid for item in batch):
                return "این آلبوم قبلاً به آزمون دیگری وصل شده است."
            for item in batch:
                if item.get("used"):
                    continue
                job_id=uuid.uuid4().hex[:16]
                db["jobs"][job_id]={"uid":uid,"exam":eid,"file":item["file"],"name":item["name"],
                    "format":item.get("format","pdf"),"caption":item["caption"],
                    "status":"queued","done":[],"created":int(time.time())}
                item.update(used=True,exam=eid)
                e["jobs"].append(job_id)
            return f"کلید برای «{e['name']}» در صف خواندن است. پس از بررسی، آن را در وب‌اپ تأیید کن."


    async def handle(self, upd):
        cb=upd.get("callback_query")
        m=cb.get("message",{}) if cb else upd.get("message",{})
        actor=cb.get("from",{}) if cb else m.get("from",{})
        uid=str(actor.get("id",""))
        if m.get("chat",{}).get("type")!="private" or uid!=str(m.get("chat",{}).get("id")):
            return
        cmd=m.get("text","").split(" ")[0].split("@")[0]
        if not cb and cmd=="/id":
            return await self.say(uid,f"شناسهٔ تلگرام تو: {uid}")
        if uid not in settings.IDS:
            if not cb and cmd=="/start":
                await self.say(uid,f"شناسهٔ تلگرام تو {uid} است. برای دسترسی، این عدد باید در ALLOWED_USER_IDS ثبت شود.")
            return
        if cb:
            try:
                await self.call("answerCallbackQuery",callback_query_id=cb["id"])
            except RuntimeError:
                pass  # A delayed or replayed callback can expire before acknowledgement.
            action=cb.get("data","")
            if action.startswith("restore:") and uid==settings.ADMIN_ID:
                try:
                    backup.restore(self.db,action.split(":",1)[1])
                except ValueError as err:
                    return await self.say(uid,str(err))
                return await self.say(uid,"بازیابی کامل شد. دفتر را دوباره باز کن.")
            parts=cb.get("data","").split(":")
            if len(parts)!=3:
                return
            kind, ref, val=parts
            if kind=="p" and val.isdigit():
                return await self.choices(uid,"" if ref=="new" else ref,int(val))
            if kind!="e":
                return
            if ref!="new":
                return await self.say(uid,await self.enqueue(uid,ref,val))
            with self.db.transaction() as db:
                exam=account(db,uid)["exams"].get(val)
            if not exam or exam["status"] not in PENDING:
                return await self.say(uid,"آزمون در انتظار کلید نیست.")
            sent=await self.say(uid,f"در پاسخ به همین پیام، اسکرین‌شات‌های کلید (تکی یا آلبوم) یا PDF «{exam['name']}» را بفرست. می‌توانی شمارهٔ صفحات PDF مثل ۲-۴،۶ را در توضیح فایل بنویسی.",reply_markup={"force_reply":True})
            with self.db.transaction(True) as db:
                account(db,uid)["prompts"][str(sent["message_id"])]=val
            return
        if cmd=="/backup":
            if uid!=settings.ADMIN_ID:
                return await self.say(uid,"پشتیبان کامل در اختیار مدیر است.")
            snapshot=json.dumps(backup.export(self.db),ensure_ascii=False).encode()
            resp=await self.client.post(self.base+"sendDocument",data={"chat_id":uid,"caption":"نسخهٔ کامل سامانهٔ برگ"},files={"document":("pariya-full.json",snapshot,"application/json")},timeout=90)
            if not resp.is_success:
                raise TelegramError("sendDocument",resp.status_code)
            return
        doc=m.get("document",{})
        if uid==settings.ADMIN_ID and doc.get("file_name","").lower().endswith(".json"):
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    path=Path(tmp)/"backup.json"
                    await self.download(doc["file_id"],path)
                    preview=await asyncio.to_thread(backup.stage,self.db,path.read_bytes())
            except ValueError as err:
                return await self.say(uid,str(err))
            return await self.say(uid,f"نسخه شامل {preview['users']} کاربر، {preview['exams']} آزمون و {preview['jobs']} پردازش است. تأیید، داده‌های فعلی را جایگزین می‌کند.",
                reply_markup={"inline_keyboard":[[{"text":"تأیید جایگزینی کامل","callback_data":"restore:"+preview["token"]}]]})
        if cmd=="/key":
            return await self.choices(uid)
        if "document" in m or m.get("photo"):
            photo = bool(m.get("photo"))
            doc = max(m["photo"],key=lambda v:v["width"]*v["height"]) if photo else m["document"]
            if doc.get("file_size",0)>settings.MAX_MB*1024**2:
                return await self.say(uid,f"سقف هر فایل {settings.MAX_MB} مگابایت است. صفحه‌های کلید را جدا بفرست.")
            formats={"application/pdf":"pdf","image/jpeg":"jpg","image/png":"png"}
            ext=Path(doc.get("file_name","")).suffix.lower().lstrip(".")
            fmt="jpg" if photo else formats.get(doc.get("mime_type"),"jpg" if ext=="jpeg" else ext)
            if fmt not in {"pdf","jpg","png"}:
                return await self.say(uid,"PDF یا عکس کلید با فرمت JPEG یا PNG بفرست.")
            ref=str(m["message_id"])
            group=m.get("media_group_id")
            with self.db.transaction(True) as db:
                u=account(db,uid)
                files=u.setdefault("files",{})
                siblings=[v for k,v in files.items() if k!=ref and group and v.get("group")==group]
                files.setdefault(ref,{"file":doc["file_id"],"name":doc.get("file_name",f"key-{ref}.{fmt}")[:180],
                                      "format":fmt,"group":group,"caption":m.get("caption","")[:300]})
                eid=next((v["exam"] for v in siblings if v.get("exam")),None)
                eid=eid or u["prompts"].get(str(m.get("reply_to_message",{}).get("message_id")))
            if siblings and not eid:
                return
            if eid:
                return await self.say(uid,await self.enqueue(uid,ref,eid))
            return await self.choices(uid,ref)
        await self.say(uid,"سلام پریا! از دکمهٔ زیر وارد دفتر آزمون شو. بعد از تحویل پاسخ‌برگ، /key را بزن یا عکس‌های کلید یا PDF پاسخ‌ها را همین‌جا بفرست و آزمونش را انتخاب کن.",reply_markup=self.launch_button())

    async def release_updates(self):
        commit=os.getenv("RAILWAY_GIT_COMMIT_SHA","").strip()
        if os.getenv("NOTIFY_DEPLOYS")!="1" or not commit:
            return
        message="سامانهٔ برگ به‌روزرسانی شد. GitHub Commit "+commit[:8]+"\n"+os.getenv("RAILWAY_GIT_COMMIT_MESSAGE","")[:1300]
        with self.db.transaction(True) as db:
            releases=db.setdefault("releaseDeliveries",{})
            if commit not in releases:
                releases[commit]={u:"pending" for u in db["users"] if u in settings.IDS}
                db.setdefault("notices",[]).append({"id":commit,"at":int(time.time()),"text":message})
        while True:
            with self.db.transaction() as db:
                uid=next((u for u,state in db.get("releaseDeliveries",{}).get(commit,{}).items() if state=="pending"),None)
            if uid is None:
                return
            try:
                if uid in settings.IDS:
                    await self.say(uid,message)
                state="done"
            except TelegramError as err:
                if err.code not in (400,403):
                    await asyncio.sleep(max(5,err.retry_after))
                    continue
                state="unavailable"
            except httpx.HTTPError:
                await asyncio.sleep(15)
                continue
            with self.db.transaction(True) as db:
                if commit in db.get("releaseDeliveries",{}):
                    db["releaseDeliveries"][commit][uid]=state
            await asyncio.sleep(.2)

    async def poll(self):
        log.info("Telegram polling starting (public URL configured: %s)", bool(settings.PUBLIC))
        try:
            if settings.PUBLIC:
                await self.call("setChatMenuButton",menu_button={"type":"web_app","text":"دفتر پریا","web_app":{"url":settings.PUBLIC}})
        except Exception:
            log.warning("Menu button setup unavailable")
        while True:
            try:
                with self.db.transaction() as db:
                    offset=db["offset"]
                updates=await self.call("getUpdates",offset=offset,timeout=25,allowed_updates=["message","callback_query"])
                for upd in updates:
                    try:
                        action=upd.get("callback_query",{}).get("data","")
                        if action.startswith("restore:"):
                            await self.handle(upd)
                        else:
                            with self.db.working():
                                await self.handle(upd)
                    except TelegramError as err:
                        # A deleted chat or expired message cannot be delivered on retry.
                        if err.code not in (400,403):
                            raise
                        log.warning("Update cannot be delivered (%s)",err.code)
                    with self.db.transaction(True) as db:
                        db["offset"]=upd["update_id"]+1
            except TelegramError as err:
                log.warning("Polling returned Telegram code %s",err.code)
                if err.code==409:
                    log.warning("Check for an active webhook or another getUpdates process using this bot token.")
                await asyncio.sleep(max(2,min(300,err.retry_after)))
            except Exception as err:
                log.warning("Polling unavailable (%s)",type(err).__name__)
                await asyncio.sleep(4)

    async def download(self, file_id, path):
        info=await self.call("getFile",file_id=file_id)
        source=info["file_path"]
        size=0
        if os.path.isabs(source):
            local=Path(source).resolve()
            if not settings.LOCAL_ROOT or not local.is_relative_to(Path(settings.LOCAL_ROOT).resolve()) or local.stat().st_size>settings.MAX_MB*1024**2:
                raise ValueError("دسترسی به فایل سرور محلی تلگرام تنظیم نشده یا فایل بزرگ است.")
            import shutil
            await asyncio.to_thread(shutil.copyfile,local,path)
            return
        url=f"{settings.TELEGRAM}/file/bot{settings.TOKEN}/{source}"
        async with self.client.stream("GET",url,timeout=120) as resp:
            resp.raise_for_status()
            with path.open("wb") as out:
                async for chunk in resp.aiter_bytes(65536):
                    size+=len(chunk)
                    if size>settings.MAX_MB*1024**2:
                        raise ValueError("فایل را به چند بخش کوچک‌تر تقسیم کن.")
                    out.write(chunk)

    async def work(self):
        while True:
            with self.db.transaction() as db:
                item=next(((k,j) for k,j in db["jobs"].items() if j["status"] in {"queued","running"}),None)
            if not item:
                await asyncio.sleep(1.5)
                continue
            with self.db.working():
                jid,job=item
                uid,eid=job["uid"],job["exam"]
                with self.db.transaction(True) as db:
                    db["jobs"][jid]["status"]="running"
                    exam=account(db,uid)["exams"][eid]
                    allowed={n for n,s in questions(exam)}
                    previous={n for n,hits in exam["extracted"].items() if any(h["job"]==jid for h in hits)}
                def checkpoint(method,i,hits,total):
                    with self.db.transaction(True) as db:
                        j=db["jobs"][jid]
                        e=account(db,uid)["exams"][eid]
                        if f"{method}:{i}" in j["done"]:
                            return
                        for n,opt in set(hits):
                            entry={"option":opt,"page":i+1,"method":method,"file":job["name"],"job":jid}
                            e["extracted"].setdefault(n,[]).append(entry)
                        j["done"].append(f"{method}:{i}")
                        j["pages"]=total
                warning=""
                try:
                    with tempfile.TemporaryDirectory() as tmp:
                        path=Path(tmp)/("answers."+job.get("format","pdf"))
                        await self.download(job["file"],path)
                        failed=await asyncio.to_thread(extract,path,allowed,job["caption"],set(job["done"]),checkpoint,previous)
                        if failed:
                            warning=f"خواندن تصویری {failed} صفحه ناموفق بود. صفحه‌ها را دوباره بفرست یا کلید را دستی تکمیل کن."
                    state="done"
                except Exception as err:
                    state="failed"
                    warning=str(err) if isinstance(err,ValueError) and any("\u0600"<=c<="\u06ff" for c in str(err)) else "فایل خوانده نشد. PDF بدون رمز را دوباره بفرست یا کلید را دستی وارد کن."
                with self.db.transaction(True) as db:
                    j=db["jobs"][jid]
                    e=account(db,uid)["exams"][eid]
                    detected=sum(any(h["job"]==jid for h in hits) for hits in e["extracted"].values())
                    if state=="done" and not detected and not warning:
                        warning="هیچ گزینه‌ای از این فایل تشخیص داده نشد. صفحهٔ کلید را جدا بفرست یا گزینه‌ها را دستی تکمیل کن."
                    j.update(status=state,warning=warning,detected=detected)
                    e["status"]="review"
                    e["rev"]+=1
                    name=e["name"]
                    coverage=sum(len({h["option"] for h in hits})==1 for hits in e["extracted"].values())
                try:
                    await self.say(uid,f"«{name}» · "+(warning or f"برای {detected} سؤال در این فایل گزینه پیدا شد. برای تطبیق و تکمیل کلید، دفتر را باز کن.") + f"\n{coverage} از {len(allowed)} سؤال یک گزینهٔ مشخص دارد.",reply_markup=self.launch_button(eid))
                except Exception:
                    log.warning("Could not send review notification")
