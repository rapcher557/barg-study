"""Deterministic scoring; assumptions for the illustrative cohort are versioned."""
import math
import statistics

SUBJECTS = {
    "bio": {"label": "زیست‌شناسی", "weight": 12, "mean": 30, "sd": 20, "count": 45},
    "physics": {"label": "فیزیک", "weight": 7, "mean": 20, "sd": 22, "count": 30},
    "chem": {"label": "شیمی", "weight": 9, "mean": 25, "sd": 21, "count": 35},
    "math": {"label": "ریاضی", "weight": 7, "mean": 15, "sd": 20, "count": 30},
    "geo": {"label": "زمین‌شناسی", "weight": 1, "mean": 20, "sd": 23, "count": 15},
}
MODEL = "practice-z-v1"
COHORT_SIZE = 100_000
# Cross-subject correlation assumed in the illustrative reference population.
CORRELATION = 0.5

def estimate(percentages, single=False):
    used = {s: p for s, p in percentages.items() if s in SUBJECTS and p is not None}
    if not used:
        return None
    w = {s: SUBJECTS[s]["weight"] for s in used}
    z = {s: (p - SUBJECTS[s]["mean"]) / SUBJECTS[s]["sd"] for s, p in used.items()}
    weighted_z = sum(w[s] * z[s] for s in used) / sum(w.values())
    variance = CORRELATION + (1 - CORRELATION) * sum((v / sum(w.values()))**2 for v in w.values())
    tail = 0.5 * math.erfc(weighted_z / math.sqrt(2 * variance))
    population = 1000 if single else COHORT_SIZE
    return {"model": "single-z-v1" if single else MODEL, "taraz": round(5000 + 1000 * weighted_z),
            "simRank": 1 + round((population - 1) * tail), "population": population,
            "complete": len(used) == len(SUBJECTS), "subjects": list(used),
            "subjectTaraz": {s: round(5000 + 1000 * v) for s, v in z.items()}}

def questions(exam):
    return [(str(n), block["subject"]) for block in exam["blocks"]
            for n in range(block["start"], block["start"] + block["count"])]

def grade(exam, key):
    rows = {b["subject"]: dict(correct=0, wrong=0, blank=0, excluded=0) for b in exam["blocks"]}
    for n, subject in questions(exam):
        right, answer = key[n], exam["answers"].get(n)
        state = "excluded" if right == 0 else "blank" if answer is None else "correct" if answer == right else "wrong"
        rows[subject][state] += 1
    percentages = {}
    for s, r in rows.items():
        total = r["correct"] + r["wrong"] + r["blank"]
        percentages[s] = round(100 * (3*r["correct"] - r["wrong"]) / (3*total), 2) if total else None
    return {"percentages": percentages, "counts": rows, "estimate": estimate(percentages)}

def trends(exams):
    completed = sorted((e for e in exams if e["status"] == "graded"), key=lambda e: (e["date"], e["created"]))
    result = {}
    for s in SUBJECTS:
        points = [{"id": e["id"], "date": e["date"], "label": e["name"], "value": e["result"]["percentages"][s]}
                  for e in completed if e["result"]["percentages"].get(s) is not None]
        if points:
            values = [p["value"] for p in points]
            result[s] = {"points": points, "last": values[-1], "best": max(values),
                         "mean": round(statistics.mean(values), 2), "n": len(points),
                         "change": round(values[-1]-values[-2], 2) if len(points)>1 else None}
    return result

def trajectory(exams):
    """Describe recent complete attempts and aggregate sheet outcomes by subject."""
    from historical import raw_rank
    completed=sorted((e for e in exams if e["status"]=="graded"),key=lambda e:(e["date"],e["created"]),reverse=True)
    included=[e for e in completed if e["result"]["estimate"] and e["result"]["estimate"]["complete"]][:3]
    recent=None
    if included:
        means={s:round(statistics.mean(e["result"]["percentages"][s] for e in included),2) for s in SUBJECTS}
        recent={"exams":[{"name":e["name"],"id":e["id"]} for e in included],"percentages":means,
                "estimate":estimate(means),"historical":raw_rank(means)}
    performance={}
    for s in SUBJECTS:
        rows=[e["result"]["counts"][s] for e in completed if s in e["result"].get("counts",{})]
        if rows:
            r={k:sum(row[k] for row in rows) for k in ("correct","wrong","blank","excluded")}
            answered=r["correct"]+r["wrong"]
            valid=answered+r["blank"]
            performance[s]={**r,"accuracy":round(100*r["correct"]/answered,1) if answered else None,
                            "attempted":round(100*answered/valid,1) if valid else None}
    return {"recent":recent,"performance":performance}
