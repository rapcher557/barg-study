"""Portable full-database snapshot, independently verifiable after a server move."""
import hashlib
import json
import secrets
import time

FORMAT = "pariya-full-backup-v1"

def digest(data):
    encoded=json.dumps(data,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
    return hashlib.sha256(encoded).hexdigest()

def export(database):
    with database.transaction() as data:
        return {"format":FORMAT,"created":int(time.time()),"sha256":digest(data),"database":data}

def inspect(raw):
    try:
        box=json.loads(raw)
        data=box["database"]
        if box["format"]!=FORMAT or box["sha256"]!=digest(data):
            raise ValueError()
        if type(data["schema"]) is not int or data["schema"]!=1 or type(data["offset"]) is not int or data["offset"]<0:
            raise ValueError()
        users,jobs=data["users"],data["jobs"]
        count=0
        for uid,user in users.items():
            exams=user["exams"]
            for field in ("insight","prompts"):
                if not isinstance(user[field],dict):
                    raise ValueError()
            for eid,exam in exams.items():
                if exam["id"]!=eid or exam["mode"] not in ("manual","sheet") or exam["status"] not in ("active","waiting","review","graded"):
                    raise ValueError()
                if not all(k in exam for k in ("rev","name","source","date","created","requestId","bookletDate")):
                    raise ValueError()
                if exam["status"]=="graded" and not isinstance(exam["result"]["percentages"],dict):
                    raise ValueError()
                if any(jobs[j]["uid"]!=uid or jobs[j]["exam"]!=eid for j in exam.get("jobs",[])):
                    raise ValueError()
            count+=len(exams)
        for jid,job in jobs.items():
            if jid not in users[job["uid"]]["exams"][job["exam"]]["jobs"]:
                raise ValueError()
        return data,{"users":len(users),"exams":count,"jobs":len(jobs),"notices":len(data.get("notices",[]))}
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError) as err:
        raise ValueError("فایل معتبر نیست یا پس از دریافت تغییر کرده است. نسخهٔ کامل پنل مدیر را انتخاب کن.") from err

def stage(database,raw):
    data,counts=inspect(raw)
    token=secrets.token_hex(16)
    with database.mutex:
        database.pending_restore=(token,time.monotonic()+900,data)
    return dict(counts,token=token)

def restore(database,token):
    with database.mutex:
        pending=database.pending_restore
        if not pending or pending[0]!=token or time.monotonic()>pending[1]:
            raise ValueError("پیش‌نمایش منقضی یا جایگزین شده است. فایل را دوباره انتخاب کن.")
        if database.busy:
            raise ValueError("یک پردازش در حال اجراست. پس از پایان آن دوباره تأیید کن.")
        with database.transaction(True) as current:
            offset=max(current["offset"],pending[2]["offset"])
            current.clear()
            current.update(pending[2])
            current["offset"]=offset
        database.pending_restore=None
