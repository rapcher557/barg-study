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
import backup as full_backup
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
        # These HTTP tests use signed Telegram identities and an offline bot transport.
        async def idle_worker(_):
            await asyncio.Event().wait()
        self.stack.enter_context(patch.object(Telegram,"poll",idle_worker))
        fake=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={})))
        self.stack.enter_context(patch("bot.httpx.AsyncClient",return_value=fake))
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

    def test_single_manual_and_sheet(self):
        for mode in ("manual","sheet"):
            body=self.body(mode)
            body.update(singleSubject="bio",percentages={"bio":30},blocks=[{"subject":"bio","start":1,"count":1}])
            eid=self.post("exams",body).json()["id"]
            if mode=="sheet":
                self.post("exams/"+eid+"/submit",{"rev":0,"answers":{"1":1}})
                self.post("exams/"+eid+"/key",{"rev":1,"key":{"1":1}})
            exam=self.client.get("/api/exams/"+eid,headers=self.h).json()
            self.assertEqual(exam["result"]["estimate"]["population"],1000)
            self.assertEqual(exam["result"]["estimate"]["subjects"],["bio"])
            self.assertFalse(exam["result"]["estimate"]["complete"])
        bad=self.body("manual")
        bad["singleSubject"]="bio"
        self.assertGreaterEqual(self.post("exams",bad).status_code,400)

    def test_admin_read_only_and_notice(self):
        eid=self.create("manual")
        url="/api/admin/exams/101/"+eid
        with patch.object(settings,"ADMIN_ID","102"):
            self.assertEqual(self.client.get(url,headers=self.h).status_code,403)
            admin_headers=self.auth(102)
            self.assertEqual(self.client.get(url,headers=admin_headers).json()["id"],eid)
            body={"requestId":str(uuid.uuid4()),"text":"اطلاعیه"}
            for _ in range(2):
                self.assertEqual(self.client.post("/api/admin/notices",headers=admin_headers,json=body).status_code,200)
            home=self.client.get("/api/home",headers=self.h).json()
            self.assertEqual(len(home["notices"]),1)
            self.assertFalse(home["isAdmin"])
            self.assertEqual(self.client.get("/api/exams/"+eid,headers=admin_headers).status_code,404)

    def test_deploy_restart(self):
        self.create("manual")
        async def run():
            bot=Telegram(self.db)
            bot.say=AsyncMock()
            with patch.dict(os.environ,{"NOTIFY_DEPLOYS":"1","RAILWAY_GIT_COMMIT_SHA":"abcd1234","RAILWAY_GIT_COMMIT_MESSAGE":"update"}):
                await bot.release_updates()
                await bot.release_updates()
            self.assertEqual(bot.say.await_count,1)
        asyncio.run(run())

    def test_cohort_validation_and_persistence(self):
        eid=self.create("manual")
        url="/api/exams/"+eid
        stats={"rev":0,"scope":"کشوری","rank":8,"population":120,"taraz":6012,"means":{"bio":0}}
        def save(body):
            return self.client.put(url+"/cohort",headers=self.h,json=body)
        self.assertGreaterEqual(save({**stats,"rank":121}).status_code,400)
        self.assertGreaterEqual(save({**stats,"means":{"bio":101}}).status_code,400)
        self.assertEqual(save(stats).status_code,200)
        self.assertEqual(save(stats).status_code,409)
        exam=self.client.get(url,headers=self.h).json()
        self.assertEqual(exam["cohort"]["means"],{"bio":0})
        self.assertEqual(exam["rev"],1)
        self.assertEqual(exam["result"]["percentages"]["bio"],0)

    def test_full_snapshot_to_fresh_volume(self):
        eid=self.create("manual")
        self.create("sheet")
        with patch.object(settings,"ADMIN_ID","102"):
            headers=self.auth(102)
            self.client.post("/api/admin/notices",headers=headers,json={"requestId":str(uuid.uuid4()),"text":"اطلاعیه"})
            with self.db.transaction(True) as db:
                db["releaseDeliveries"]={"abc":{"101":"done"}}
                db["users"]["101"]["goals"]={"bio":70}
                db["offset"]=92
            snapshot=self.client.get("/api/admin/backup",headers=headers).json()
            with tempfile.TemporaryDirectory() as folder, patch.object(main,"dbase",Database(folder)):
                target=main.dbase
                def preview(box,h=headers):
                    return self.client.post("/api/admin/restore/preview",headers=h,json=box)
                self.assertEqual(preview(snapshot,self.h).status_code,403)
                self.assertEqual(preview({**snapshot,"sha256":"bad"}).status_code,422)
                self.assertEqual(preview(snapshot["database"]).status_code,422)
                receipt=preview(snapshot).json()
                self.assertFalse(target.file.exists())
                self.assertEqual(receipt["exams"],2)
                def confirm(h):
                    return self.client.post("/api/admin/restore/confirm",headers=h,json={"token":receipt["token"]})
                self.assertEqual(confirm(self.h).status_code,403)
                with target.working():
                    self.assertEqual(confirm(headers).status_code,409)
                self.assertEqual(confirm(headers).status_code,200)
                self.assertEqual(confirm(headers).status_code,409)
                with Database(folder).transaction() as restored:
                    self.assertEqual(restored,snapshot["database"])
                self.assertEqual(self.client.get("/api/exams/"+eid,headers=self.h).status_code,200)

    def test_admin_chat_restore(self):
        eid=self.create("manual")
        raw=json.dumps(full_backup.export(self.db)).encode()
        with tempfile.TemporaryDirectory() as folder, patch.object(settings,"ADMIN_ID","102"):
            dest=Database(folder)
            async def journey():
                bot=Telegram(dest)
                bot.say=AsyncMock()
                bot.call=AsyncMock()
                async def download(key,path):path.write_bytes(raw)
                bot.download=download
                message={"from":{"id":102},"chat":{"id":102,"type":"private"},"message_id":8}
                await bot.handle({"message":dict(message,document={"file_name":"copy.json","file_id":"t"})})
                self.assertFalse(dest.file.exists())
                callback=bot.say.await_args.kwargs["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
                await bot.handle({"callback_query":{"data":callback,"id":"1","from":{"id":102},"message":message}})
            asyncio.run(journey())
            with dest.transaction() as restored:self.assertIn(eid,restored["users"]["101"]["exams"])

    def test_authorization_isolation(self):
        self.assertEqual(self.client.get("/api/home").status_code,401)
        self.assertEqual(self.client.post("/api/login",json={"initData":signed(999)}).status_code,403)
        for bad in [signed(age=3700),signed()+"0",signed()+"&hash=other",""]:
            self.assertEqual(self.client.post("/api/login",json={"initData":bad}).status_code,401)
        eid=self.create("manual")
        other=self.auth(102)
        self.assertEqual(self.client.get("/api/exams/"+eid,headers=other).status_code,404)
        self.assertEqual(self.client.get("/api/admin/backup",headers=other).status_code,403)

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
        backup=full_backup.export(self.db)["database"]
        with tempfile.TemporaryDirectory() as folder:
            Path(folder,"pariya.json").write_text(json.dumps(backup),encoding="utf-8")
            with Database(folder).transaction() as db:
                self.assertEqual(len(db["users"]["101"]["exams"]),4)
                self.assertEqual(set(db["users"]),{"101"})

    def test_goals_validation_isolation_restoration_and_races(self):
        def put(version, values):
            return self.client.put("/api/goals",headers=self.h,json={"version":version,"values":values})
        self.assertEqual(self.client.get("/api/home",headers=self.h).json()["goals"],{})
        self.assertEqual(put(0,{"bio":60,"geo":0}).json(),{"version":1})
        self.assertEqual(put(0,{"bio":60,"geo":0}).status_code,200)
        self.assertEqual(put(0,{"bio":70}).status_code,409)
        for values in ({"bio":101},{"bogus":10},{"bio":True}):
            self.assertEqual(put(1,values).status_code,422)
        self.assertEqual(self.client.get("/api/home",headers=self.auth(102)).json()["goals"],{})
        self.assertEqual(full_backup.export(self.db)["database"]["users"]["101"]["goals"],{"bio":60,"geo":0})
        self.assertEqual(put(1,{}).status_code,200)

    def test_manual_edit_updates_home_history_and_scenario(self):
        eid=self.create("manual")
        url="/api/exams/"+eid+"/percentages"
        p={"bio":45,"math":30,"chem":32,"physics":28,"geo":15}
        def edit(rev,values):
            return self.client.put(url,headers=self.h,json={"rev":rev,"percentages":values})
        self.assertEqual(edit(0,p).json(),{"rev":1})
        self.assertEqual(edit(0,p).status_code,200)
        self.assertEqual(edit(0,{"bio":0}).status_code,409)
        self.assertEqual(edit(1,{}).status_code,422)
        h=self.client.get("/api/home",headers=self.h).json()
        self.assertEqual(len(h["exams"]),1)
        self.assertEqual(h["series"]["bio"]["last"],45)
        self.assertEqual(self.client.get("/api/trajectory",headers=self.h).json()["recent"]["percentages"],p)

    def review_sheet(self):
        eid=self.create("sheet")
        base="exams/"+eid
        self.post(base+"/submit",{"rev":0,"answers":{"1":1,"2":3}})
        key={"1":1,"2":2,"3":3,"4":0}
        self.post(base+"/key",{"rev":1,"key":key})
        return eid,key

    def test_spaced_review_does_not_change_exam_and_uses_tehran_days(self):
        from datetime import date
        eid,key=self.review_sheet()
        url="practice/"+eid+"/2"
        read=lambda:self.client.get("/api/practice",headers=self.h).json()["cards"]
        attempt={"requestId":str(uuid.uuid4()),"examRev":2,"version":0,"option":2,
                 "reason":"careless","note":"واحد را دوباره بخوان"}
        with patch("practice.today",return_value=date(2026,12,2)):
            cards=read()
            self.assertEqual([(c["n"],c["kind"]) for c in cards],[("2","wrong"),("3","blank")])
            self.assertFalse(any("correct" in c for c in cards))
            reply=self.post(url,attempt).json()
            self.assertEqual(reply,{"correct":2,"hit":True,"afterDays":3,"next":"2026-12-05"})
            self.assertEqual(self.post(url,attempt).json(),reply)
            self.assertEqual(self.post(url,dict(attempt,requestId=str(uuid.uuid4()))).status_code,409)
            self.assertEqual(sum(c["due"] for c in read()),1)
            self.assertEqual(self.client.get("/api/home",headers=self.h).json()["reviewDue"],1)
            self.assertEqual(self.client.get("/api/practice",headers=self.auth(102)).json()["cards"],[])
        with patch("practice.today",return_value=date(2026,12,5)):
            self.assertEqual(sum(c["due"] for c in read()),2)
            result=self.post(url,dict(attempt,requestId=str(uuid.uuid4()),version=1,option=1)).json()
            self.assertEqual((result["hit"],result["afterDays"],result["next"]),(False,1,"2026-12-06"))
        exam=self.client.get("/api/exams/"+eid,headers=self.h).json()
        self.assertEqual(exam["answers"]["2"],3)
        self.assertEqual(exam["key"],key)
        self.assertEqual(exam["result"]["counts"]["bio"],{"correct":1,"wrong":1,"blank":1,"excluded":0})
        self.assertEqual(exam["practice"]["2"]["attempts"],2)
        self.assertEqual(full_backup.export(self.db)["database"]["users"]["101"]["exams"][eid]["practice"]["2"]["note"],attempt["note"])

    def test_regrading_updates_review_pool_and_rejects_stale_card(self):
        eid,key=self.review_sheet()
        payload={"requestId":str(uuid.uuid4()),"examRev":2,"version":0,"option":2}
        self.post(f"practice/{eid}/2",payload)
        key["2"]=3
        first=self.post(f"exams/{eid}/key",{"rev":2,"key":key})
        self.assertEqual(first.status_code,200)
        self.assertEqual(self.post(f"exams/{eid}/key",{"rev":2,"key":key}).status_code,200)
        self.assertEqual(self.post(f"practice/{eid}/2",payload).status_code,409)
        e=self.client.get("/api/exams/"+eid,headers=self.h).json()
        self.assertEqual(e["rev"],3)
        self.assertNotIn("2",e["practice"])
        self.assertEqual([c["n"] for c in self.client.get("/api/practice",headers=self.h).json()["cards"]],["3"])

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

    def test_album_shared_selection_and_late_photo(self):
        eid=self.create("sheet")
        self.post("exams/"+eid+"/submit",{"rev":0,"answers":{}})
        async def album():
            bot=Telegram(self.db)
            bot.call=AsyncMock()
            bot.say=AsyncMock()
            base={"chat":{"type":"private","id":101},"from":{"id":101},"media_group_id":"album"}
            async def photo(n):
                await bot.handle({"message":dict(base,message_id=n,photo=[
                    {"width":80,"height":80,"file_id":"thumbnail"},
                    {"width":900,"height":900,"file_id":str(n)}])})
            await photo(101)
            await photo(102)
            self.assertEqual(bot.say.await_count,1)
            await bot.handle({"callback_query":{"id":"cb","from":base["from"],"message":base,"data":"e:101:"+eid}})
            await photo(103)
            await photo(103)
            with self.db.transaction() as db:
                jobs=list(db["jobs"].values())
                self.assertEqual([j["file"] for j in jobs],["101","102","103"])
                self.assertTrue(all(j["format"]=="jpg" and j["exam"]==eid for j in jobs))
        asyncio.run(album())

    def test_screenshot_overlap(self):
        events=[]
        with tempfile.TemporaryDirectory() as tmp, pymupdf.open() as doc:
            pix=doc.new_page().get_pixmap()
            for index,ext in enumerate(("png","jpg")):
                path=Path(tmp)/("key."+ext)
                pix.save(path)
                rows=[{"q":90,"option":2},{"q":91+index,"option":3}]
                with patch.object(settings,"NVIDIA","fixture"), patch.object(pdfkeys,"completion",return_value={"answers":rows}):
                    pdfkeys.extract(path,{"90","91","92"},"",set(),lambda method,page,hits,total:events.extend(hits))
        self.assertEqual(set(events),{("90",2),("91",3),("92",3)})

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

    def test_explicit_headers_do_not_count_distractors_in_explanations(self):
        self.assertEqual(pdfkeys.explicit_pairs("در سؤال ۵ گزینه ۳ اشتباه است.",{"5"}),[])
        self.assertEqual(pdfkeys.explicit_pairs("۵- گزینه ۳ درست نیست",{"5"}),[])
        self.assertEqual(pdfkeys.explicit_pairs("۵- گزینه ۲ و گزینه ۳",{"5"}),[("5",2),("5",3)])

    def test_repeated_vision_failures_return_partial_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"pages.pdf"
            with pymupdf.open() as doc:
                for _ in range(7):
                    doc.new_page()
                doc[0].insert_text((60,60),"1: 2")
                doc.save(f)
            events=[]
            with patch.object(settings,"NVIDIA","fixture"), patch.object(pdfkeys,"visual_pairs",side_effect=TimeoutError()) as vision:
                missed=pdfkeys.extract(f,{"1","2"},"",set(),lambda *args:events.append(args))
            self.assertEqual(vision.call_count,3)
            self.assertEqual(missed,7)
            self.assertTrue(any(("1",2) in entry[2] for entry in events))

    def test_nvidia_adapter_parses_real_response_shape_and_retries_rate_limit(self):
        from unittest.mock import Mock
        response=Mock(status_code=200)
        response.json.return_value={"choices":[{"message":{"content":'{"cards":[{"subject":"bio","action":"timed"}]}'}}]}
        limited=Mock(status_code=429,headers={"retry-after":"1"})
        with patch.object(settings,"NVIDIA","fixture"),patch("ai.time.sleep"),patch("ai.httpx.post",side_effect=[limited,response]) as post:
            self.assertEqual(ai.coach({"bio":{"last":50}})[0]["subject"],"bio")
            self.assertEqual(post.call_count,2)
            self.assertEqual(post.call_args.kwargs["json"]["stream"],False)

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
