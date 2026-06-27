"""Ranked Excel export (openpyxl). Produces a styled, filterable workbook."""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from rolescout.models import ScoredJob

log = logging.getLogger(__name__)

_HEADERS = [
    ("Rank", 6), ("New", 5), ("Score", 8), ("Title", 38), ("Company", 22),
    ("Tier", 14), ("Seniority", 10), ("Location", 26), ("Loc Key", 14),
    ("Est. CTC (LPA)", 13), ("Comp Basis", 30), ("Remote", 8), ("Source", 9),
    ("Tech", 7), ("Growth", 8), ("Comp", 7), ("Loc", 7), ("Company Q", 10),
    ("Interview", 10), ("Competition", 12), ("MBA+", 7), ("URL", 50),
]

_HEADER_FILL = PatternFill("solid", fgColor="1F2937")
_HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
_NEW_FILL = PatternFill("solid", fgColor="DCFCE7")
_HI_FILL = PatternFill("solid", fgColor="BBF7D0")
_MID_FILL = PatternFill("solid", fgColor="FEF9C3")
_LO_FILL = PatternFill("solid", fgColor="FEE2E2")


def _score_fill(score: float) -> PatternFill | None:
    if score >= 0.75:
        return _HI_FILL
    if score >= 0.6:
        return _MID_FILL
    if score < 0.5:
        return _LO_FILL
    return None


def export_ranked(
    jobs: list[ScoredJob],
    out_dir: str | Path,
    new_fingerprints: set[str] | None = None,
    filename: str | None = None,
) -> Path:
    new_fingerprints = new_fingerprints or set()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = filename or f"rolescout_{datetime.now():%Y-%m-%d}.xlsx"
    path = out_dir / fname

    wb = Workbook()
    ws = wb.active
    ws.title = "Top Roles"

    for col, (label, width) in enumerate(_HEADERS, start=1):
        cell = ws.cell(row=1, column=col, value=label)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = width

    for r, sj in enumerate(jobs, start=2):
        b = sj.breakdown
        p = sj.posting
        is_new = "🆕" if p.fingerprint in new_fingerprints else ""
        row = [
            sj.rank, is_new, round(sj.final_score, 4), p.title, p.company,
            sj.tier.value, sj.seniority.value, p.location, sj.location_key,
            round(sj.comp.lpa, 1), sj.comp.basis, "Yes" if p.is_remote else "",
            p.source, round(b.technical_match, 2), round(b.career_growth, 2),
            round(b.compensation_potential, 2), round(b.location_preference, 2),
            round(b.company_quality, 2), round(b.interview_probability, 2),
            round(b.competition, 2), round(b.mba_bonus, 3), p.url,
        ]
        for c, val in enumerate(row, start=1):
            ws.cell(row=r, column=c, value=val)
        fill = _score_fill(sj.final_score)
        if fill:
            ws.cell(row=r, column=3).fill = fill
        if is_new:
            ws.cell(row=r, column=2).fill = _NEW_FILL
        url_cell = ws.cell(row=r, column=len(_HEADERS))
        if p.url:
            url_cell.hyperlink = p.url
            url_cell.font = Font(color="2563EB", underline="single")

    last_col = get_column_letter(len(_HEADERS))
    ws.auto_filter.ref = f"A1:{last_col}{max(2, len(jobs) + 1)}"
    ws.freeze_panes = "A2"

    _write_summary(wb, jobs, len(new_fingerprints))
    wb.save(path)
    log.info("Wrote %d ranked roles -> %s", len(jobs), path)
    return path


def _write_summary(wb: Workbook, jobs: list[ScoredJob], new_count: int) -> None:
    ws = wb.create_sheet("Run Summary")
    by_tier: dict[str, int] = {}
    by_loc: dict[str, int] = {}
    for sj in jobs:
        by_tier[sj.tier.value] = by_tier.get(sj.tier.value, 0) + 1
        by_loc[sj.location_key] = by_loc.get(sj.location_key, 0) + 1

    rows = [
        ("Generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Roles in shortlist", len(jobs)),
        ("New since last run", new_count),
        ("Top score", round(jobs[0].final_score, 4) if jobs else 0),
        ("", ""),
        ("By company tier", ""),
        *sorted(by_tier.items(), key=lambda x: -x[1]),
        ("", ""),
        ("By location", ""),
        *sorted(by_loc.items(), key=lambda x: -x[1]),
    ]
    for r, (k, v) in enumerate(rows, start=1):
        ws.cell(row=r, column=1, value=k).font = Font(bold=k in (
            "By company tier", "By location", "Generated"))
        ws.cell(row=r, column=2, value=v)
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 22
