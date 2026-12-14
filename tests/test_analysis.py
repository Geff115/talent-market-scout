from datetime import datetime, timezone

from talent_scout import analysis as a


def post(i, title="Data Analyst", company="Acme", lo=None, hi=None, predicted=False):
    return {"id": str(i), "title": title, "company": company, "location": "Pune",
            "created": "2026-12-10T00:00:00Z", "salary_min": lo, "salary_max": hi,
            "salary_is_predicted": predicted}


def test_dedupe_by_id_and_content():
    items = [post(1), post(1, company="B"), post(2), post(3, company="B")]
    assert [p["id"] for p in a.dedupe(items)] == ["1", "3"]


def test_annualise_hourly_monthly_yearly():
    assert a.annualise(30, "USD") == 62400
    assert a.annualise(5000, "USD") == 60000
    assert a.annualise(90000, "USD") == 90000


def test_salary_stats_ignores_predicted_and_missing():
    items = [post(1, lo=50000, hi=70000), post(2, lo=80000), post(3, hi=100000),
             post(4, lo=999999, predicted=True), post(5)]
    stats = a.salary_stats(items, "USD")
    assert stats["disclosed"] == 3 and stats["median"] == 80000
    assert stats["disclosed_share"] == 0.6


def test_salary_stats_too_few_values():
    assert a.salary_stats([post(1, lo=50000)], "USD")["median"] is None
    assert a.salary_stats([], "USD")["disclosed_share"] == 0.0


def test_skills_merge_variants_once_per_posting():
    counts = a.skill_counts([{"skills": ["Postgres", "PostgreSQL"]}, {"skills": ["postgresql"]}])
    assert counts == [("postgresql", 2)]


def test_role_name_is_not_a_skill():
    counts = a.skill_counts([{"skills": ["Software Engineering", "Linux"]}], exclude=["Software Engineer"])
    assert counts == [("linux", 1)]


def test_demand_stats():
    stats = a.demand_stats([post(1)], now=datetime(2026, 12, 14, tzinfo=timezone.utc))
    assert stats["posted_last_14_days"] == 1 and stats["median_age_days"] == 4


def test_outlook_and_number_guard():
    assert a.hiring_outlook(5000, 100, None)[0] == "Hard to fill"
    assert a.hiring_outlook(50, 40, None)[0] == "Favourable"
    assert a.hiring_outlook(5000, 3, None)[0] == "Competitive"
    assert a.unsupported_numbers("Pay is 1,200 and 77", "1200") == ["77"]
