"""Apify-backed job source.

One class drives any actor; per-actor `input builders` and `normalizers` adapt
the actor's bespoke schema to our canonical JobPosting. Adding a new actor =
registering two small functions, no class changes (Open/Closed).
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any, Callable

from tenacity import retry, stop_after_attempt, wait_exponential

from rolescout.config import SourceCfg
from rolescout.models import JobPosting
from rolescout.sources.base import JobSource

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Per-actor adapters. Keyed by logical source name (config `sources[].name`).
# ---------------------------------------------------------------------------

def _first(d: dict[str, Any], *keys: str, default: str = "") -> str:
    for k in keys:
        v = d.get(k)
        if v:
            return str(v)
    return default


def _linkedin_input(title: str, location: str, rows: int) -> dict[str, Any]:
    return {
        "title": title,
        "location": location,
        "rows": rows,
        "proxy": {"useApifyProxy": True},
    }


def _linkedin_normalize(item: dict[str, Any]) -> JobPosting:
    return JobPosting(
        source="linkedin",
        external_id=_first(item, "id", "jobId", "trackingId"),
        title=_first(item, "title", "jobTitle"),
        company=_first(item, "companyName", "company"),
        location=_first(item, "location", "formattedLocation"),
        url=_first(item, "jobUrl", "link", "url"),
        description=_first(item, "descriptionText", "description"),
        is_remote="remote" in _first(item, "location", "title").lower(),
        salary_raw=_first(item, "salary", "salaryInfo", "compensation"),
        posted_at=_first(item, "postedAt", "publishedAt", "listedAt"),
    )


def _indeed_input(title: str, location: str, rows: int) -> dict[str, Any]:
    return {
        "position": title,
        "location": location,
        "country": "IN",
        "maxItemsPerSearch": rows,      # actor's real cap field (pay-per-result)
        "parseCompanyDetails": False,
        "saveOnlyUniqueItems": True,
    }


def _indeed_normalize(item: dict[str, Any]) -> JobPosting:
    return JobPosting(
        source="indeed",
        external_id=_first(item, "id", "jobkey", "positionName"),
        title=_first(item, "positionName", "title"),
        company=_first(item, "company", "companyName"),
        location=_first(item, "location", "formattedLocation"),
        url=_first(item, "url", "jobUrl", "link"),
        description=_first(item, "description", "descriptionText", "snippet"),
        is_remote=bool(item.get("remoteWorkModel"))
        or "remote" in _first(item, "location").lower(),
        salary_raw=_first(item, "salary", "salarySnippet", "estimatedSalary"),
        posted_at=_first(item, "postingDateParsed", "postedAt", "date"),
    )


InputBuilder = Callable[[str, str, int], dict[str, Any]]
Normalizer = Callable[[dict[str, Any]], JobPosting]

_ADAPTERS: dict[str, tuple[InputBuilder, Normalizer]] = {
    "linkedin": (_linkedin_input, _linkedin_normalize),
    "indeed": (_indeed_input, _indeed_normalize),
}


class ApifyJobSource(JobSource):
    def __init__(self, client: Any, cfg: SourceCfg) -> None:
        if cfg.name not in _ADAPTERS:
            raise ValueError(f"No Apify adapter registered for source '{cfg.name}'")
        self._client = client
        self._cfg = cfg
        self.name = cfg.name
        self._build_input, self._normalize = _ADAPTERS[cfg.name]

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        reraise=True,
    )
    def _run_actor(self, run_input: dict[str, Any]) -> list[dict[str, Any]]:
        run = self._client.actor(self._cfg.actor_id).call(run_input=run_input)
        dataset_id = run["defaultDatasetId"]
        return list(self._client.dataset(dataset_id).iterate_items())

    def fetch(self, titles: Iterable[str], locations: Iterable[str]) -> list[JobPosting]:
        postings: list[JobPosting] = []
        for title in titles:
            for location in locations:
                run_input = self._build_input(title, location, self._cfg.results_per_query)
                try:
                    items = self._run_actor(run_input)
                except Exception as exc:  # one query failing must not kill the run
                    log.warning("[%s] query failed (%s @ %s): %s", self.name, title, location, exc)
                    continue
                for it in items:
                    try:
                        postings.append(self._normalize(it))
                    except Exception as exc:
                        log.debug("[%s] normalize skipped: %s", self.name, exc)
                log.info("[%s] %-32s @ %-18s -> %d items", self.name, title, location, len(items))
        return postings


def normalize_items(source_name: str, items: list[dict[str, Any]]) -> list[JobPosting]:
    """Normalize raw Apify dataset items (e.g. fetched via the Apify MCP) using
    the same per-actor normalizer as the live source. Lets a scheduled task feed
    MCP-fetched data through the identical scoring path."""
    if source_name not in _ADAPTERS:
        raise ValueError(f"No Apify adapter registered for source '{source_name}'")
    _, normalize = _ADAPTERS[source_name]
    out: list[JobPosting] = []
    for it in items:
        try:
            out.append(normalize(it))
        except Exception as exc:
            log.debug("[%s] normalize skipped: %s", source_name, exc)
    return out


def build_sources(client: Any, cfgs: list[SourceCfg]) -> list[JobSource]:
    """Factory: instantiate enabled, adapter-registered sources only."""
    out: list[JobSource] = []
    for c in cfgs:
        if not c.enabled:
            continue
        if c.name not in _ADAPTERS:
            log.warning("Skipping source '%s' (no adapter)", c.name)
            continue
        out.append(ApifyJobSource(client, c))
    return out
