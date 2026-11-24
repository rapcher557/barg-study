"""Run with python -m unittest discover -s tests -v. No live services used."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, suppress
import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode
import uuid

sandbox=tempfile.TemporaryDirectory()
os.environ.update(DATA_DIR=sandbox.name, DEMO_MODE="0", TELEGRAM_BOT_TOKEN="test-only",
                  PUBLIC_URL="", ALLOWED_USER_IDS="101,102", NVIDIA_API_KEY="")
import httpx
import pymupdf
from fastapi.testclient import TestClient
import ai, main, pdfkeys, settings
from bot import Telegram
from historical import SCORECARDS, historical_rank, raw_rank
from scoring import estimate, grade
from store import Database

def signed(uid=101, age=0):
    data={"user":json.dumps({"id":uid}),"auth_date":str(int(time.time())-age),"query_id":"test"}
    message="\n".join(f"{k}={v}" for k,v in sorted(data.items())).encode()
    data["hash"]=hmac.new(hmac.digest(b"WebAppData",settings.TOKEN.encode(),"sha256"),message,hashlib.sha256).hexdigest()
    return urlencode(data)

class ApiCase(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.folder=self.stack.enter_context(tempfile.TemporaryDirectory())
        self.db=Database(self.folder)
        self.stack.enter_context(patch.object(main,"dbase",self.db))
        self.client=self.stack.enter_context(TestClient(main.app))
        self.h=self.auth(101)

    def auth(self,uid):
        r=self.client.post("/api/login",json={"initData":signed(uid)})
        return {"Authorization":"Bearer "+r.json()["token"]}

    def body(self,mode):
        return {"name":"آزمون نمونه","source":"ماز","date":"۱۴۰۵/۰۹/۰۳","bookletDate":"۱۴۰۴/۰۸/۱۶",
                "mode":mode,"requestId":str(uuid.uuid4()),"minutes":95,
                "blocks":[{"subject":"bio","start":1,"count":3},{"subject":"math","start":4,"count":1}],
                "percentages":{"bio":0,"physics":-33.33}}

    def create(self,mode):
        r=self.client.post("/api/exams",json=self.body(mode),headers=self.h)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()["id"]

    def post(self,url,body):
        return self.client.post("/api/"+url,json=body,headers=self.h)

    def test_authorization_isolation(self):
        self.assertEqual(self.client.get("/api/home").status_code,401)
        self.assertEqual(self.client.post("/api/login",json={"initData":signed(999)}).status_code,403)
        for bad in [signed(age=3700),signed()+"0",signed()+"&hash=other",""]:
            self.assertEqual(self.client.post("/api/login",json={"initData":bad}).status_code,401)
        eid=self.create("manual")
        other=self.auth(102)
        self.assertEqual(self.client.get("/api/exams/"+eid,headers=other).status_code,404)
        self.assertEqual(self.client.get("/api/export",headers=other).json()["users"]["102"]["exams"],{})

    def test_manual_retries_zero_and_missing(self):
        data=self.body("manual")
        eid=self.post("exams",data).json()["id"]
        self.assertEqual(self.post("exams",data).json()["id"],eid)
        e=self.client.get("/api/exams/"+eid,headers=self.h).json()
        self.assertEqual(e["result"]["percentages"],{"bio":0,"physics":-33.33})
        self.assertFalse(e["result"]["estimate"]["complete"])
        self.assertEqual(e["result"]["historical"]["status"],"incomplete")
        self.assertEqual(e["date"],"1405/09/03")
        self.assertEqual(len(self.client.get("/api/home",headers=self.h).json()["exams"]),1)
        for p in [{"bio":-34},{"bio":100.1},{"bio":None},{}]:
            self.assertEqual(self.post("exams",dict(data,requestId=str(uuid.uuid4()),percentages=p)).status_code,422)

    def test_rolling_scenario_order_filter_and_portable_export(self):
        p={s:50 for s in main.SUBJECTS}
        for day,value,source in [(12,40,"ماز"),(15,70,"ماز"),(1,20,"ماز"),(14,10,"قلم‌چی")]:
            self.post("exams",dict(self.body("manual"),date=f"1405/06/{day}",source=source,percentages=dict(p,bio=value)))
        data=self.client.get("/api/trajectory",headers=self.h,params={"source":"ماز"}).json()
        self.assertEqual(len(data["recent"]["exams"]),3)
        self.assertEqual(data["recent"]["percentages"]["bio"],43.33)
        backup=self.client.get("/api/export",headers=self.h).json()
        with tempfile.TemporaryDirectory() as folder:
            Path(folder,"pariya.json").write_text(json.dumps(backup),encoding="utf-8")
            with Database(folder).transaction() as db:
                self.assertEqual(len(db["users"]["101"]["exams"]),4)
                self.assertEqual(set(db["users"]),{"101"})

    def test_sheet_form_validation(self):
        data=self.body("sheet")
        data["blocks"][1]["start"]=2
        self.assertEqual(self.post("exams",data).status_code,422)
        self.assertEqual(self.post("exams",dict(self.body("manual"),date="۱۴۰۴/۱۲/۳۰")).status_code,422)
        self.assertEqual(self.post("exams",dict(self.body("manual"),date="۱۴۰۳/۱۲/۳۰")).status_code,200)

    def test_timer_persistence_concurrent_revisions_and_regrading(self):
        eid=self.create("sheet")
        url="exams/"+eid
        with self.db.transaction(True) as db:
            db["users"]["101"]["exams"][eid]["deadline"]=int(time.time())-1
        def put(option):
            return self.client.put("/api/"+url+"/answers",json={"rev":0,"answers":{"1":option}},headers=self.h).status_code
        with ThreadPoolExecutor(2) as t:
            self.assertEqual(sorted(t.map(put,[1,2])),[200,409])
        with patch.object(main,"dbase",Database(self.folder)):
            e=self.client.get("/api/"+url,headers=self.h).json()
            self.assertEqual(len(e["answers"]),1)
        body={"rev":1,"answers":{"1":1,"2":4,"4":1}}
        self.assertEqual(self.post(url+"/submit",body).status_code,200)
        self.assertEqual(self.post(url+"/submit",body).status_code,200)
        self.assertEqual(self.post(url+"/key",{"rev":2,"key":{"1":1}}).status_code,422)
        key={"1":1,"2":2,"3":3,"4":0}
        self.assertEqual(self.post(url+"/key",{"rev":2,"key":key}).status_code,200)
        e=self.client.get("/api/"+url,headers=self.h).json()
        self.assertEqual(e["result"]["counts"]["bio"],{"correct":1,"wrong":1,"blank":1,"excluded":0})
        self.assertEqual(e["result"]["percentages"],{"bio":22.22,"math":None})
        key["2"]=4
        self.assertEqual(self.post(url+"/key",{"rev":3,"key":key}).status_code,200)
        self.assertEqual(self.client.get("/api/"+url,headers=self.h).json()["result"]["percentages"]["bio"],66.67)

    def test_bot_pdf_to_review_to_report_and_other_exam_isolation(self):
        ids=[self.create("sheet") for _ in range(2)]
        for eid in ids:self.post("exams/"+eid+"/submit",{"rev":0,"answers":{"1":1,"2":3}})
        async def journey():
            fake_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={})))
            with patch("bot.httpx.AsyncClient",return_value=fake_client):
                bot=Telegram(self.db)
            bot.call=AsyncMock(return_value=True)
            bot.say=AsyncMock(return_value={"message_id":91})
            msg={"chat":{"type":"private","id":101},"from":{"id":101},"message_id":301}
            await bot.handle({"message":dict(msg,document={"file_name":"نمونه.pdf","file_id":"pdf-fixture"})})
            choices=bot.say.await_args.kwargs["reply_markup"]["inline_keyboard"]
            self.assertEqual(len(choices),2)
            callback={"id":"cb","from":{"id":101},"message":msg,"data":"e:301:"+ids[1]}
            await bot.handle({"callback_query":callback})
            await bot.handle({"callback_query":callback})
            with self.db.transaction() as db:
                self.assertEqual(len(db["jobs"]),1)
            async def download(file_id,path):
                with pymupdf.open() as doc:
                    page=doc.new_page()
                    page.insert_text((70,70),"1: 1\n2: 2\n3: 3\n4: 4")
                    doc.save(path)
            bot.download=download
            task=asyncio.create_task(bot.work())
            try:
                for _ in range(150):
                    await asyncio.sleep(.02)
                    with self.db.transaction() as db:
                        if next(iter(db["jobs"].values()))["status"]=="done":break
                else:self.fail("PDF job did not finish")
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):await task
                await bot.client.aclose()
        asyncio.run(journey())
        url="exams/"+ids[1]
        e=self.client.get("/api/"+url,headers=self.h).json()
        self.assertEqual(e["status"],"review")
        extracted={n:hits[0]["option"] for n,hits in e["extracted"].items()}
        self.assertEqual(extracted,{"1":1,"2":2,"3":3,"4":4})
        self.assertEqual(self.client.get("/api/exams/"+ids[0],headers=self.h).json()["extracted"],{})
        extracted["2"]=3
        self.post(url+"/key",{"rev":e["rev"],"key":extracted})
        report=self.client.get("/api/"+url,headers=self.h).json()
        self.assertEqual(report["extracted"]["2"][0]["option"],2)
        self.assertEqual(report["key"]["2"],3)
        self.assertEqual(report["result"]["counts"]["bio"]["correct"],2)

class ModelCase(unittest.TestCase):
    def test_model_assumptions_and_history(self):
        means={s:v["mean"] for s,v in main.SUBJECTS.items()}
        self.assertEqual(estimate(means)["taraz"],5000)
        for r in SCORECARDS:
            p={s:getattr(r,s) for s in means}
            h=raw_rank(p)
            self.assertEqual(h["examples"][0]["rank"],r.rank)
            bounds=next(y for y in historical_rank(r.final)["years"] if y["year"]==r.year)
            self.assertEqual((bounds["low"],bounds["high"]),(r.rank,r.rank))
        self.assertEqual(raw_rank({s:100 for s in means})["status"],"outside")

    def test_negative_and_all_blanks(self):
        e={"blocks":[{"subject":"bio","start":1,"count":3}],"answers":{"1":4,"2":4,"3":4}}
        key={"1":1,"2":1,"3":1}
        self.assertEqual(grade(e,key)["percentages"]["bio"],-33.33)
        e["answers"]={}
        self.assertEqual(grade(e,key)["percentages"]["bio"],0)

    def test_real_rtl_typeset_pdf_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"key.pdf"
            with pymupdf.open() as doc:
                page=doc.new_page()
                page.insert_htmlbox(pymupdf.Rect(20,20,550,300),'<div dir="rtl">سؤال ۱ – گزینهٔ «۲»<br>سؤال ۲ – گزینهٔ «۴»</div>')
                doc.save(path)
            events=[]
            with patch.object(settings,"NVIDIA","fixture"),patch.object(pdfkeys,"visual_pairs") as vision:
                pdfkeys.extract(path,{"1","2"},"",set(),lambda *a:events.append(a))
                self.assertEqual(set(events[0][2]),{("1",2),("2",4)})
                self.assertFalse(vision.called)
                events.clear()
                pdfkeys.extract(path,{"1","2"},"",{"text:0"},lambda *a:events.append(a))
                self.assertEqual(events,[])

    def test_persian_scan_pages_and_schema(self):
        self.assertEqual(pdfkeys.explicit_pairs("سؤال ١ – گزینهٔ «۲»\n۲) گزینۀ ۴",{"1","2"}),[("1",2),("2",4)])
        self.assertEqual(pdfkeys.selected_pages("۲-۴،۶",10),[1,2,3,5])
        with self.assertRaises(ValueError):pdfkeys.selected_pages("۳-۹",4)
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"scan.pdf"
            with pymupdf.open() as doc:
                doc.new_page()
                doc.new_page()
                doc.save(f)
            events=[]
            result={"answers":[{"q":2,"option":3},{"q":2,"option":4},{"q":90,"option":1}]}
            with patch.object(settings,"NVIDIA","fixture"),patch.object(pdfkeys,"completion",return_value=result) as nim:
                pdfkeys.extract(f,{"2"},"۲",set(),lambda *args:events.append(args))
                content=nim.call_args.args[2]
                self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
            self.assertEqual(events[-1],("vision",1,[("2",3),("2",4)],1))
        with patch.object(ai,"completion",return_value={"cards":[{"subject":"bio","action":"timed"}]}):
            self.assertEqual(ai.coach({"bio":{"wrong":0}})[0]["subject"],"bio")
        with patch.object(ai,"completion",return_value={"cards":[{"subject":"invented","action":"errors"}]}):
            with self.assertRaises(ValueError):ai.coach({"bio":{}})

if __name__=="__main__":
    unittest.main()
