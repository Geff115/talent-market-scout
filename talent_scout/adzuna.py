"""Adzuna client and the LangChain tool that exposes it to the model."""
import os
import re
import time

import requests
from langchain_core.tools import tool

BASE = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
PAGE_SIZE = 50


class AdzunaError(Exception):
    pass


def _get(country: str, page: int, params: dict, attempts: int = 4) -> dict:
    """GET with backoff. Error messages never include the URL, which holds the API key."""
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        raise AdzunaError("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set")
    query = {**params, "app_id": app_id, "app_key": app_key, "content-type": "application/json"}
    reason = "unknown error"
    for attempt in range(attempts):
        try:
            response = requests.get(BASE.format(country=country, page=page), params=query, timeout=20)
            if response.status_code == 200:
                return response.json()
            reason = f"HTTP {response.status_code}"
            if response.status_code not in (429, 500, 502, 503, 504):
                break  # bad request or bad key: retrying will not help
        except (requests.RequestException, ValueError) as exc:
            reason = type(exc).__name__
        if attempt < attempts - 1:
            time.sleep(2 ** (attempt + 1))
    raise AdzunaError(f"Adzuna request failed: {reason}")


def _normalise(raw: dict) -> dict:
    return {
        "id": str(raw.get("id", "")),
        "title": raw.get("title") or "",
        "company": (raw.get("company") or {}).get("display_name") or "",
        "location": (raw.get("location") or {}).get("display_name") or "",
        "created": raw.get("created") or "",
        "description": raw.get("description") or "",
        "salary_min": raw.get("salary_min"),
        "salary_max": raw.get("salary_max"),
        "salary_is_predicted": str(raw.get("salary_is_predicted", "0")) == "1",
        "url": re.sub(r"&utm_source=[^&]*", "", raw.get("redirect_url") or ""),  # holds the app_id
    }


@tool(response_format="content_and_artifact")
def search_jobs(title: str, country: str = "", where: str = "", max_days_old: int = 30,
                max_results: int = 50):
    """Search live job postings whose title matches `title`.

    Call once per title variant. max_results can be up to 100.
    """
    found, total, error = [], 0, None
    params = {"title_only": title, "max_days_old": max_days_old, "results_per_page": PAGE_SIZE}
    if where:
        params["where"] = where
    wanted = max(1, min(max_results, 100))
    try:
        for page in range(1, (wanted - 1) // PAGE_SIZE + 2):
            try:
                data = _get(country, page, params)
            except AdzunaError as exc:
                if "HTTP 400" not in str(exc) or "title_only" not in params:
                    raise
                params["what"] = params.pop("title_only")  # fall back to keyword search
                data = _get(country, page, params)
            total = data.get("count", total)
            results = data.get("results", [])
            found.extend(_normalise(r) for r in results)
            if len(results) < PAGE_SIZE:
                break
    except AdzunaError as exc:
        error = str(exc)  # keep whatever earlier pages returned
    summary = f"{len(found)} postings fetched for '{title}' ({total} matches)"
    if error:
        summary += f"; error: {error}"
    return summary, {"postings": found[:wanted], "total": total, "error": error}
