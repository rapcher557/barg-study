"""Private review cards derived from confirmed, graded answer sheets."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from scoring import questions

try:
    TEHRAN = ZoneInfo("Asia/Tehran")
except ZoneInfoNotFoundError:
    TEHRAN = timezone(timedelta(hours=3, minutes=30))

INTERVALS = (3, 7, 14, 30)

def today():
    return datetime.now(TEHRAN).date()

def eligible(exam, number):
    correct = exam.get("key", {}).get(number)
    return (exam["status"] == "graded" and exam["mode"] == "sheet"
            and correct in (1, 2, 3, 4) and exam["answers"].get(number) != correct)

def due_count(user, day):
    cutoff = day.isoformat()
    return sum(1 for exam in user["exams"].values()
               for n in exam.get("key", {})
               if eligible(exam, n) and exam.get("practice", {}).get(n, {}).get("next", "") <= cutoff)

def cards(user, day):
    result = []
    for exam in user["exams"].values():
        if exam["status"] != "graded" or exam["mode"] != "sheet":
            continue
        records = exam.get("practice", {})
        for n, subject in questions(exam):
            if not eligible(exam, n):
                continue
            record = records.get(n, {})
            due = record.get("next", "")
            result.append({
                "exam": exam["id"], "name": exam["name"], "date": exam["date"],
                "subject": subject, "n": n, "kind": "wrong" if n in exam["answers"] else "blank",
                "version": record.get("version", 0), "examRev": exam["rev"],
                "due": not due or due <= day.isoformat(), "next": due,
                "reason": record.get("reason", ""), "note": record.get("note", ""),
            })
    result.sort(key=lambda c:(not c["due"], c["next"], c["date"], c["exam"], int(c["n"])))
    return result

def record_attempt(exam, number, submission, day):
    records = exam.setdefault("practice", {})
    previous = records.get(number, {})
    if submission.examRev != exam["rev"] or not eligible(exam, number):
        raise ValueError("کلید آزمون تغییر کرده است. کارت مرور را دوباره باز کن.")
    if str(submission.requestId) == previous.get("requestId"):
        return previous["feedback"]
    if submission.version != previous.get("version", 0):
        raise ValueError("این کارت در دستگاه دیگری مرور شده است. دفتر مرور را دوباره باز کن.")
    if previous.get("next","") > day.isoformat():
        raise ValueError("مرور این سؤال ثبت شده و نوبت بعدی آن هنوز نرسیده است.")
    correct = exam["key"][number]
    hit = correct == submission.option
    streak = previous.get("streak", 0) + 1 if hit else 0
    interval = INTERVALS[min(streak, len(INTERVALS))-1] if hit else 1
    due = (day + timedelta(days=interval)).isoformat()
    result = {"correct":correct, "hit":hit, "afterDays":interval, "next":due}
    records[number] = {"version":submission.version+1, "streak":streak,
                       "attempts":previous.get("attempts",0)+1,"last":day.isoformat(),
                       "next":due,"reason":submission.reason,"note":submission.note.strip(),
                       "option":submission.option,"requestId":str(submission.requestId),"feedback":result}
    return result
