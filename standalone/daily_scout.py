#!/usr/bin/env python3
"""Self-contained daily ranker for the Claude scheduled-task path.

Why this exists separately from src/rolescout: a scheduled task runs in a fresh
workspace with no access to the project tree, so the run must depend only on the
stdlib + openpyxl. This file mirrors the package's rules in one portable script.

Usage:
    python daily_scout.py indeed:raw_indeed.json [linkedin:raw_li.json] out.xlsx

Each SOURCE:PATH is a JSON array of raw Apify dataset items from that actor.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime

# ------------------------------ config (inline) -----------------------------
# TODO: these mirror config/config.example.yaml — edit to match your own
# config/config.yaml before running. Kept inline (not loaded from YAML)
# because this script must run standalone with only stdlib + openpyxl.
WEIGHTS = {
    "technical_match": 0.30, "career_growth": 0.20, "compensation_potential": 0.20,
    "location_preference": 0.10, "company_quality": 0.10,
    "interview_probability": 0.05, "competition": 0.05,
}
MIN_LPA, PREF_LPA = 0.0, 0.0  # TODO: your comp floor / preferred (INR LPA)
FX = {"INR": 1.0, "USD": 86.0, "SGD": 64.0, "GBP": 109.0, "EUR": 93.0, "JPY": 0.57}
BANDS = {
    "faang": {"junior": 35, "mid": 55, "senior": 90},
    "global_ai": {"junior": 40, "mid": 70, "senior": 120},
    "tier1_product": {"junior": 24, "mid": 38, "senior": 60},
    "funded_startup": {"junior": 18, "mid": 28, "senior": 45},
    "unknown": {"junior": 12, "mid": 20, "senior": 32},
    "consultancy": {"junior": 7, "mid": 12, "senior": 20},
}
FAANG = ["google", "alphabet", "microsoft", "amazon", "aws", "apple", "meta",
         "facebook", "nvidia", "databricks", "snowflake"]
GLOBAL_AI = ["anthropic", "openai", "deepmind", "mistral", "cohere", "perplexity",
             "hugging face", "scale ai", "together ai", "fireworks", "cerebras", "groq", "xai"]
TIER1 = []  # TODO: your strong-product-company list (high comp, good growth)
CONSULTANCY = []  # TODO: mass-hiring consultancies to down-rank/exclude
TITLE_BLOCK = ["support", "customer success", "qa", "quality assurance", "sdet", "tester",
               "low code", "low-code", "no-code", "maintenance", "helpdesk", "service desk",
               "intern", "internship", "sales", "business development", "recruiter"]
# TODO: your location priorities (0-1); _default applies to anything unlisted
LOC_SCORES = {
    "remote-worldwide": 0.85,
    "_default": 0.20,
}
# TODO: align to your own resume/skills
TECH = {"high": [], "medium": [], "low": []}
GROWTH_POS = ["senior", "staff", "lead", "ownership", "0 to 1", "0-1", "greenfield",
              "architect", "design", "platform", "founding", "scale", "mentorship"]
GROWTH_NEG = ["maintenance", "legacy", "bug fix", "support"]
MBA_KW = []  # TODO: optional secondary-alignment bonus keywords
NICHE = []  # TODO: niche skills that reduce perceived competition
SHORTLIST = 40

_SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|lead|architect|sde\s*[3-4]|l[4-7])\b", re.I)
_JUNIOR = re.compile(r"\b(junior|jr\.?|intern|fresher|graduate|entry[\s-]?level|sde\s*1|associate)\b", re.I)
_NUM = re.compile(r"(\d[\d,]*\.?\d*)\s*(lpa|lakhs?|lacs?|crores?|cr|k|mn|m)?", re.I)
_MULT = {"lpa": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7,
         "crores": 1e7, "cr": 1e7, "k": 1e3, "m": 1e6, "mn": 1e6}


def _clamp(x): return max(0.0, min(1.0, x))
def _norm(s): return re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).strip()
def _hits(blob, terms): return sum(1 for t in terms if t.lower() in blob)


def normalize(source, it):
    g = (lambda *ks: next((str(it[k]) for k in ks if it.get(k)), ""))
    if source == "indeed":
        title, company = g("positionName", "title"), g("company", "companyName")
        loc, url = g("location"), g("url", "jobUrl")
        desc, sal = g("description", "snippet"), g("salary", "salarySnippet")
    else:  # linkedin
        title, company = g("title", "jobTitle"), g("companyName", "company")
        loc, url = g("location"), g("jobUrl", "link", "url")
        desc, sal = g("descriptionText", "description"), g("salary", "salaryInfo")
    return {"source": source, "title": title, "company": company, "location": loc,
            "url": url, "description": desc, "salary_raw": sal,
            "is_remote": "remote" in (loc + " " + title).lower(),
            "blob": f" {title} \n {desc} ".lower()}


def tier_of(company):
    c = _norm(company)
    if not c: return "unknown"
    for n in FAANG:
        if n in c: return "faang"
    for n in GLOBAL_AI:
        if n in c: return "global_ai"
    for n in CONSULTANCY:
        if n in c: return "consultancy"
    for n in TIER1:
        if n in c: return "tier1_product"
    return "unknown"


def seniority_of(title, desc):
    t = f"{title} {desc[:400]}"
    if _SENIOR.search(t): return "senior"
    if _JUNIOR.search(t): return "junior"
    return "mid"


def parse_salary(raw):
    if not raw or not raw.strip(): return None
    text = raw.lower()
    cur = next((c for c, hs in [("INR", ("₹", "inr", "rs", "lpa", "lakh", "lac", "crore")),
                                ("USD", ("$", "usd")), ("GBP", ("£", "gbp")),
                                ("EUR", ("€", "eur")), ("SGD", ("sgd", "s$")),
                                ("JPY", ("¥", "jpy", "yen"))] if any(h in text for h in hs)), "INR")
    period = 12.0 if any(t in text for t in ("/mo", "per month", "a month", "monthly")) else \
        2080.0 if any(t in text for t in ("/hr", "per hour", "hourly")) else 1.0
    du = 1e7 if ("crore" in text or re.search(r"\bcr\b", text)) else \
        1e5 if ("lpa" in text or "lakh" in text or "lac" in text) else 1.0
    vals = []
    for n, suf in _NUM.findall(text):
        try: b = float(n.replace(",", ""))
        except ValueError: continue
        if b: vals.append(b * (_MULT.get(suf.lower(), du) if suf else du))
    if not vals: return None
    lpa = round((min(vals) + max(vals)) / 2 * period * FX.get(cur, 1.0) / 1e5, 2)
    return lpa if 1.0 <= lpa <= 2000.0 else None


def comp_of(job, tier, sen):
    lpa = parse_salary(job["salary_raw"])
    if lpa is not None: return lpa, True, f"parsed: {job['salary_raw'][:50]}"
    band = BANDS.get(tier, BANDS["unknown"])
    return float(band.get(sen, band["mid"])), False, f"estimated: {tier}/{sen}"


def loc_key(loc, remote):
    l = _norm(loc)
    if remote or "remote" in l:
        return "remote-india" if ("india" in l or not l or l == "remote") else "remote-worldwide"
    for k in sorted((k for k in LOC_SCORES if not k.startswith("_")), key=len, reverse=True):
        if k.replace("-", " ") in l: return k
    return "_default"


def keep(job, tier, lpa):
    t = job["title"].lower()
    for b in TITLE_BLOCK:
        if b in t: return False
    if not job["title"] or not job["company"]: return False
    if tier in ("faang", "global_ai"): return True
    if tier == "consultancy" and lpa < PREF_LPA: return False
    return lpa >= MIN_LPA


def score(job, tier, sen, lpa, explicit, lk):
    blob = job["blob"]
    tech = _clamp((_hits(blob, TECH["high"]) * 3 + _hits(blob, TECH["medium"]) * 2 +
                   _hits(blob, TECH["low"])) / 12.0)
    g = 0.5 + 0.07 * _hits(blob, GROWTH_POS) - 0.10 * _hits(blob, GROWTH_NEG)
    g += 0.15 if sen == "senior" else (-0.05 if sen == "junior" else 0)
    g += 0.1 if tier in ("faang", "global_ai", "tier1_product") else 0
    growth = _clamp(g)
    if lpa <= MIN_LPA: cmp = 0.40
    elif lpa <= PREF_LPA: cmp = 0.40 + 0.35 * (lpa - MIN_LPA) / max(1e-6, PREF_LPA - MIN_LPA)
    else: cmp = 0.75 + 0.25 * min(1.0, (lpa - PREF_LPA) / PREF_LPA)
    if not explicit: cmp *= 0.9
    if tier in ("faang", "global_ai"): cmp = max(cmp, 0.85)
    cmp = _clamp(cmp)
    loc = _clamp(LOC_SCORES.get(lk, LOC_SCORES["_default"]))
    cq = {"faang": 1.0, "global_ai": 1.0, "tier1_product": 0.8, "funded_startup": 0.55,
          "unknown": 0.4, "consultancy": 0.15}[tier]
    ip = 0.6 + {"junior": 0.25, "mid": 0.10, "senior": -0.20}[sen]
    ip += {"faang": -0.15, "global_ai": -0.15, "tier1_product": -0.05, "funded_startup": 0.05,
           "unknown": 0.10, "consultancy": 0.15}[tier]
    ip = _clamp(ip)
    comp = 0.55
    comp += -0.20 if lk == "remote-worldwide" else (-0.10 if lk == "remote-india" else
            (0.10 if lk in ("bangalore", "bengaluru", "hyderabad") else 0))
    comp += -0.20 if tier in ("faang", "global_ai") else 0
    comp += 0.15 if _hits(blob, NICHE) >= 2 else 0
    comp = _clamp(comp)
    mba_h = _hits(blob, MBA_KW)
    mba = 0.03 if mba_h >= 2 else (0.015 if mba_h == 1 else 0)
    subs = {"technical_match": tech, "career_growth": growth, "compensation_potential": cmp,
            "location_preference": loc, "company_quality": cq, "interview_probability": ip,
            "competition": comp}
    total = min(1.0, sum(subs[k] * WEIGHTS[k] for k in WEIGHTS) + mba)
    subs["mba_bonus"] = mba
    return round(total, 6), subs, cq


def run(specs, out_path):
    rows = []
    for spec in specs:
        src, _, path = spec.partition(":")
        items = json.loads(open(path, encoding="utf-8").read())
        if isinstance(items, dict): items = items.get("items", [])
        rows += [normalize(src.strip(), it) for it in items]

    seen, uniq = set(), []
    for j in rows:
        fp = (j["company"].lower(), j["title"].lower(), j["location"].lower())
        if fp not in seen:
            seen.add(fp); uniq.append(j)

    scored = []
    for j in uniq:
        tier = tier_of(j["company"]); sen = seniority_of(j["title"], j["description"])
        lpa, explicit, basis = comp_of(j, tier, sen)
        if not keep(j, tier, lpa): continue
        lk = loc_key(j["location"], j["is_remote"])
        total, subs, cq = score(j, tier, sen, lpa, explicit, lk)
        scored.append({**j, "tier": tier, "sen": sen, "lpa": lpa, "explicit": explicit,
                       "basis": basis, "lk": lk, "total": total, "subs": subs, "cq": cq})

    scored.sort(key=lambda s: (round(s["total"], 2), LOC_SCORES.get(s["lk"], 0.2),
                               1 if s["tier"] in ("faang", "global_ai") else 0, s["lpa"],
                               s["cq"], 1 if s["explicit"] else 0), reverse=True)
    top = scored[:SHORTLIST]
    _to_excel(top, out_path)
    return len(rows), len(uniq), len(uniq) - len(scored), len(top), out_path


def _to_excel(rows, path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    hdr = [("Rank", 6), ("Score", 8), ("Title", 40), ("Company", 22), ("Tier", 14),
           ("Seniority", 10), ("Location", 26), ("Est. CTC (LPA)", 13), ("Comp Basis", 30),
           ("Source", 9), ("Tech", 7), ("Growth", 8), ("Comp", 7), ("Loc", 7),
           ("Company Q", 10), ("Interview", 10), ("Competition", 12), ("MBA+", 7), ("URL", 50)]
    wb = Workbook(); ws = wb.active; ws.title = "Top Roles"
    hf, ff = PatternFill("solid", fgColor="1F2937"), Font(bold=True, color="FFFFFF")
    for c, (lab, w) in enumerate(hdr, 1):
        cell = ws.cell(1, c, lab); cell.fill = hf; cell.font = ff
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(c)].width = w
    for r, s in enumerate(rows, 2):
        sb = s["subs"]
        vals = [r - 1, round(s["total"], 4), s["title"], s["company"], s["tier"], s["sen"],
                s["location"], round(s["lpa"], 1), s["basis"], s["source"],
                round(sb["technical_match"], 2), round(sb["career_growth"], 2),
                round(sb["compensation_potential"], 2), round(sb["location_preference"], 2),
                round(sb["company_quality"], 2), round(sb["interview_probability"], 2),
                round(sb["competition"], 2), round(sb["mba_bonus"], 3), s["url"]]
        for c, v in enumerate(vals, 1): ws.cell(r, c, v)
        sc = s["total"]
        fill = "BBF7D0" if sc >= 0.75 else "FEF9C3" if sc >= 0.6 else "FEE2E2" if sc < 0.5 else None
        if fill: ws.cell(r, 2).fill = PatternFill("solid", fgColor=fill)
        uc = ws.cell(r, len(hdr))
        if s["url"]: uc.hyperlink = s["url"]; uc.font = Font(color="2563EB", underline="single")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(hdr))}{max(2, len(rows) + 1)}"
    wb.save(path)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2:
        print("usage: daily_scout.py SOURCE:PATH [SOURCE:PATH ...] OUT.xlsx"); sys.exit(2)
    *specs, out = args
    if not out.endswith(".xlsx"):
        specs, out = args, f"rolescout_{datetime.now():%Y-%m-%d}.xlsx"
    fetched, uniq, dropped, top, p = run(specs, out)
    print(f"[daily_scout] {fetched} in, {uniq} unique, {dropped} filtered, {top} ranked -> {p}")
