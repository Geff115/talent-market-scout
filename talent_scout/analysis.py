"""Pure functions: dedupe, pay, skills, confidence, outlook. No LLM, no network.

Every number in the brief is produced here, so it can be traced to postings.
"""
import re
import statistics
from collections import Counter
from datetime import datetime, timezone

CURRENCIES = {
    "gb": "GBP", "us": "USD", "in": "INR", "au": "AUD", "ca": "CAD", "de": "EUR",
    "fr": "EUR", "nl": "EUR", "it": "EUR", "es": "EUR", "at": "EUR", "be": "EUR",
    "br": "BRL", "ch": "CHF", "mx": "MXN", "nz": "NZD", "pl": "PLN", "sg": "SGD",
    "za": "ZAR",
}

SKILL_ALIASES = {
    "postgres": "postgresql", "postgre sql": "postgresql",
    "js": "javascript", "ts": "typescript",
    "node": "node.js", "nodejs": "node.js",
    "react.js": "react", "reactjs": "react",
    "k8s": "kubernetes",
    "amazon web services": "aws",
    "google cloud": "gcp", "google cloud platform": "gcp",
    "ms excel": "excel", "microsoft excel": "excel",
    "powerbi": "power bi", "microsoft power bi": "power bi",
    "ml": "machine learning",
    "py": "python", "python3": "python",
    "golang": "go",
}


def normalise_skill(skill: str) -> str:
    key = re.sub(r"\s+", " ", skill.strip().lower()).strip(".,;:")
    return SKILL_ALIASES.get(key, key)


def _key(posting: dict) -> tuple:
    clean = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    return clean(posting["title"]), clean(posting["company"]), clean(posting["location"])


def dedupe(postings: list) -> list:
    """Drop repeats by id and by (title, company, location), since ads are reposted."""
    ids, keys, unique = set(), set(), []
    for p in postings:
        if p["id"] in ids or _key(p) in keys:
            continue
        ids.add(p["id"])
        keys.add(_key(p))
        unique.append(p)
    return unique


def annualise(value: float, currency: str) -> float:
    """Guess the pay period from magnitude and convert to a yearly figure.

    Adzuna gives no period field. Small values are treated as hourly (x2080),
    mid values as monthly (x12), everything else as yearly. This is a heuristic.
    """
    hourly_max, monthly_max = (2000, 100_000) if currency == "INR" else (500, 12_000)
    if value < hourly_max:
        return value * 2080
    if value < monthly_max:
        return value * 12
    return value


def salary_stats(postings: list, currency: str) -> dict:
    """Median and middle 50% of employer-stated pay. Adzuna estimates are excluded."""
    values = []
    for p in postings:
        low, high = p.get("salary_min"), p.get("salary_max")
        stated = [v for v in (low, high) if v and v > 0]
        if not stated or p.get("salary_is_predicted"):
            continue
        values.append(annualise(sum(stated) / len(stated), currency))
    n = len(values)
    result = {
        "currency": currency, "period": "year", "disclosed": n,
        "disclosed_share": round(n / len(postings), 3) if postings else 0.0,
        "median": None, "p25": None, "p75": None,
    }
    if n >= 3:  # quartiles of 1 or 2 values would be misleading
        q1, q2, q3 = statistics.quantiles(values, n=4, method="inclusive")
        result.update(p25=round(q1), median=round(q2), p75=round(q3))
    return result


def skill_counts(extracted: list, top: int = 10, exclude: list | None = None) -> list:
    """Count each skill once per posting. Role names are not skills."""
    skip = set()
    for name in exclude or []:
        base = normalise_skill(name)
        skip.add(base)
        skip.add(re.sub(r"(engineer|developer)$", "engineering", base))
    counter = Counter()
    for item in extracted:
        counter.update({normalise_skill(s) for s in item["skills"] if s.strip()} - skip)
    return counter.most_common(top)


def demand_stats(postings: list, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    ages = []
    for p in postings:
        try:
            created = datetime.fromisoformat(p["created"].replace("Z", "+00:00"))
            ages.append((now - created).days)
        except (ValueError, KeyError, AttributeError, TypeError):
            continue
    employers = Counter(p["company"] for p in postings if p["company"])
    return {
        "relevant_postings": len(postings),
        "posted_last_14_days": sum(a <= 14 for a in ages),
        "median_age_days": round(statistics.median(ages)) if ages else None,
        "top_employers": employers.most_common(5),
    }


def confidence(n: int, high: int, medium: int) -> str:
    return "High" if n >= high else "Medium" if n >= medium else "Low"


def hiring_outlook(market_total: int, relevant: int, seniority: str | None) -> tuple:
    """Rule on demand volume. Postings measure demand only, not talent supply."""
    found = min(relevant, market_total)  # thin local data counts, even after widening
    if found < 10:
        return "Competitive", (f"Matching postings for the requested search: {found}. Too few to judge, "
                               "so Competitive is a cautious default.")
    senior = bool(seniority) and any(w in seniority.lower() for w in ("senior", "lead", "principal", "staff"))
    base = f"{market_total} matching postings are live"
    if market_total >= 2000 or (senior and market_total >= 500):
        return "Hard to fill", base + (" for a senior profile." if senior else ", which signals heavy demand.")
    if market_total >= 200:
        return "Competitive", base + ", so several employers are chasing the same profile."
    return "Favourable", base + ", a modest level of competing demand."


def unsupported_numbers(text: str, facts: str) -> list:
    """Numbers the LLM wrote that do not appear in the facts it was given."""
    norm = lambda s: {m.replace(",", "") for m in re.findall(r"\d[\d,]*(?:\.\d+)?", s)}
    return sorted(norm(text) - norm(facts))
