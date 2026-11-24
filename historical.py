"""Look up anonymized, publicly reported nationwide experimental-science scorecards.

The final-score lookup brackets within the same admissions year. The raw-score
lookup returns observations from similar five-subject profiles, including each
candidate's academic-record score, which also influenced their national rank.
Neither lookup uses the simulated mock-exam scale as a national final score.
"""
from dataclasses import dataclass
from math import isfinite, sqrt
from collections.abc import Mapping


@dataclass(frozen=True)
class Scorecard:
    year: int
    rank: int  # Nationwide, without regional quota
    academic: int
    final: int  # Combined admission score, not the exam-only score
    bio: float
    physics: float
    chem: float
    math: float
    geo: float
    post: str

    @property
    def source(self):
        return f"https://t.me/{self.post}"


# Numbers as printed by the publishers. Many percentages are rounded. All
# entries explicitly identify the cohort year and use a national rank. A case
# with only a regional rank cannot be included as a substitute.
SCORECARDS = (
    Scorecard(1403, 19591, 9482, 8861, 53, 43, 26, 19, 40, "Glia_konkor/4277"),
    Scorecard(1403, 23944, 9595, 8688, 20, 42, 34, 33, 0, "Glia_konkor/4280"),
    Scorecard(1403, 2013, 9358, 10194, 76, 88, 58, 54, 33, "Glia_konkor/4286"),
    Scorecard(1403, 29636, 8778, 8495, 41, 37, 38, 21, 33, "Glia_konkor/4295"),
    Scorecard(1403, 12688, 9146, 9187, 59, 34, 40, 34, 44, "Glia_konkor/4677"),
    Scorecard(1403, 10455, 9018, 9310, 67, 69, 50, 21, 38, "Glia_konkor/4687"),
    Scorecard(1404, 31091, 8741, 8277, 35, 37, 12, 26, 14, "Glia_konkor/5518"),
    Scorecard(1404, 8332, 10252, 9338, 44, 24, 30, 13, 50, "Glia_konkor/6752"),
    Scorecard(1404, 8424, 9396, 9330, 48, 56, 46, 36, 29, "Glia_konkor/7230"),
    Scorecard(1404, 43071, 7901, 7903, 52, 22, 29, 9, 44, "Glia_konkor/7679"),
    Scorecard(1404, 15060, 10032, 8934, 31, 27, 17, 12, 29, "Glia_konkor/8302"),
    Scorecard(1404, 14220, 8959, 8976, 48, 62, 32, 30, 64, "Glia_konkor/8557"),
    Scorecard(1404, 87346, 6812, 6837, 28, 20, 18, 10, 0, "makam_ir/19488"),
    Scorecard(1405, 2578, 10212, 9929, 51.12, 52.88, 41.91, 32.23, 60, "Glia_konkor/14593"),
    Scorecard(1405, 40704, 8789, 8013, 20, 9, 32.39, 3.34, 2.23, "Glia_konkor/14626"),
    Scorecard(1405, 458, 10248, 10650, 71.12, 83.34, 60, 45.56, 75.56, "Glia_konkor/14654"),
)

# Used here as distance weights, not to build the national final score.
WEIGHTS = {"bio": 12, "physics": 7, "chem": 9, "math": 7, "geo": 1}
METHOD_SOURCE = "https://blog.taraz.org/wp-content/uploads/2025/08/vijeh-nameh-1404-01.pdf"
PROFILE_NOTE = (
    "بازه از رتبهٔ کشوریِ نمونه‌های منتشرشده با درصدهای نزدیک ساخته می‌شود. "
    "نمونه‌ها خوداظهاری و محدودند. سختی آزمون و نمرهٔ سابقهٔ تحصیلی می‌توانند رتبهٔ واقعی را تغییر دهند."
)
SCORE_NOTE = (
    "برای هر سال، دو کارنامه با نزدیک‌ترین نمرهٔ کل نهایی در بالا و پایین عدد ورودی انتخاب شده‌اند. "
    "بازه، رتبهٔ کشوری همین نمونه‌هاست. خارج از پوشش هر سال عددی محاسبه نمی‌شود."
)


def raw_rank(percentages):
    """Compare to at most four neighbors within 14 weighted RMS points.

    Major subjects must each be within 25 percentage points. Geology carries
    weight 1. Cutoffs are design choices for descriptive similarity, not fitted
    or validated predictive thresholds.
    """
    result = {
        "status": "incomplete", "low": None, "high": None, "sampleCount": 0,
        "totalSamples": len(SCORECARDS), "years": [], "examples": [],
        "note": PROFILE_NOTE,
    }
    if not isinstance(percentages, Mapping):
        return result
    try:
        if any(isinstance(percentages[k], bool) for k in WEIGHTS):
            return result
        values = {k: float(percentages[k]) for k in WEIGHTS}
    except (KeyError, ValueError, TypeError, OverflowError):
        return result
    if any(not isfinite(v) or not -33.34 <= v <= 100 for v in values.values()):
        return result

    matches = []
    for row in SCORECARDS:
        gaps = {k: abs(v - getattr(row, k)) for k, v in values.items()}
        if any(gaps[k] > 25 for k in ("bio", "physics", "chem", "math")):
            continue
        distance = sqrt(sum(gaps[k] ** 2 * w for k, w in WEIGHTS.items()) / sum(WEIGHTS.values()))
        if distance <= 14:
            matches.append((distance, row))
    matches.sort(key=lambda pair: pair[0])
    examples = [
        {"year": r.year, "rank": r.rank, "academicScore": r.academic, "finalScore": r.final,
         "source": r.source, "distance": round(d, 1),
         "percentages": {k: getattr(r, k) for k in WEIGHTS}}
        for d, r in matches[:4]
    ]
    result.update(examples=examples, sampleCount=len(examples),
                  years=sorted({r["year"] for r in examples}))
    if not examples:
        result.update(status="outside", note="در نمونه‌های موجود کارنامه‌ای با درصدهای نزدیک پیدا نشد. " + PROFILE_NOTE)
    elif len(examples) == 1:
        result.update(status="single", note="فقط یک کارنامهٔ نزدیک موجود است. برای ساختن بازه حداقل دو نمونه لازم است. " + PROFILE_NOTE)
    else:
        ranks = [r["rank"] for r in examples]
        result.update(status="matched", low=min(ranks), high=max(ranks))
    return result


def historical_rank(final_score):
    """Bracket a caller-supplied national final score separately by year."""
    result = {"status": "outside", "years": [], "note": SCORE_NOTE}
    if isinstance(final_score, bool):
        return result
    try:
        value = float(final_score)
    except (ValueError, TypeError, OverflowError):
        return result
    if not isfinite(value):
        return result
    for year in sorted({r.year for r in SCORECARDS}):
        rows = sorted((r for r in SCORECARDS if r.year == year), key=lambda r: r.final)
        if not rows[0].final <= value <= rows[-1].final:
            continue
        below = max((r for r in rows if r.final <= value), key=lambda r: r.final)
        above = min((r for r in rows if r.final >= value), key=lambda r: r.final)
        anchors = (below,) if below == above else (below, above)
        result["years"].append({
            "year": year, "low": min(r.rank for r in anchors), "high": max(r.rank for r in anchors),
            "sampleCount": len(anchors), "yearSamples": len(rows), "sources": [r.source for r in anchors],
            "scoreBounds": [below.final, above.final],
        })
    if result["years"]:
        result["status"] = "matched"
    return result
