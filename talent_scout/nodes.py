"""Graph nodes and routing functions."""
import json

from langgraph.types import Send, interrupt

from . import analysis, prompts
from .adzuna import search_jobs
from .llm import structured, tool_caller
from .models import (Assessment, BatchAnalysis, Insight, MarketBrief, Narrative,
                     Recommendations, SearchPlan)

BATCH_SIZE = 25
MAX_RETRIES = 2
MAX_CLARIFY = 2
MIN_POSTINGS = 30
MAX_POSTINGS = 300
MIN_PAY_SAMPLE = 5  # no salary band from fewer stated salaries


def intake(state):
    request = {k: (v.strip() if isinstance(v, str) else v) for k, v in state["request"].items()}
    target = max(MIN_POSTINGS, min(state.get("target") or 100, MAX_POSTINGS))
    return {"request": request, "target": target, "qa": [], "postings": [], "retries": 0}


def assess(state):
    payload = {"request": state["request"], "clarifications": state["qa"]}
    result = structured(Assessment, prompts.ASSESS, json.dumps(payload))
    return {"assessment": result.model_dump()}


def route_after_assess(state):
    a = state["assessment"]
    if not a["is_clear"] and len(state["qa"]) < MAX_CLARIFY:
        return "clarify"
    return "make_plan"


def clarify(state):
    # Only interrupt() lives here: the node re-runs on resume, so no LLM call is repeated.
    questions = state["assessment"]["questions"][:3] or ["Which role and location do you mean?"]
    answer = interrupt({"type": "clarify", "questions": questions})
    return {"qa": state["qa"] + [{"questions": questions, "answer": str(answer).strip()}]}


def make_plan(state):
    a = state["assessment"]
    assumptions = list(a["assumptions"])
    if not a["is_clear"]:
        assumptions.append(f"Still ambiguous after {MAX_CLARIFY} rounds; used the best reading.")
    country = a["country"].lower().strip()
    if country not in analysis.CURRENCIES:
        assumptions.append("Location is unknown or not covered by Adzuna, so no search was run.")
        return {"plan": {"titles": [a["role"]], "where": a["where"], "country": "", "max_days_old": 30},
                "assumptions": assumptions}
    request = json.dumps({"role": a["role"], "seniority": a["seniority"],
                          "details": state["request"].get("details")})
    titles = structured(SearchPlan, prompts.PLAN, request).title_variants[:4] or [a["role"]]
    mode = state["request"].get("work_mode")
    if mode:
        assumptions.append(f"Work mode '{mode}' is not filtered: Adzuna has no reliable field for it.")
    wanted = (state["request"].get("currency") or "").upper()
    local = analysis.CURRENCIES[country]
    if wanted and wanted != local:
        assumptions.append(f"Pay is shown in {local}; no exchange rate is applied to get {wanted}.")
    return {"plan": {"titles": titles, "where": a["where"], "country": country, "max_days_old": 30},
            "assumptions": assumptions}


def review_plan(state):
    reply = interrupt({"type": "review_plan", "plan": state["plan"]})
    reply = str(reply).strip()
    if reply.lower() in ("", "y", "yes", "ok", "approve"):
        return None
    titles = [t.strip() for t in reply.split(",") if t.strip()][:4]
    return {"plan": {**state["plan"], "titles": titles},
            "assumptions": ["The user edited the job titles in the search plan."]}


def route_after_plan(state):
    if not state["plan"]["country"]:
        return "write_brief"
    return "review_plan" if state.get("review_plan") else "fetch"


def fetch(state):
    plan, errors = state["plan"], []
    ask = json.dumps({"title_variants": plan["titles"], "target_postings": state["target"]})
    try:
        calls = tool_caller([search_jobs], prompts.FETCH, ask).tool_calls
    except Exception as exc:  # model outage should not stop the search
        calls, errors = [], [f"Tool-calling model failed ({type(exc).__name__}); used the plan directly."]
    # gpt-oss on Groq returns one tool call per turn, so code covers the titles it left out.
    per_title = min(state["target"] // len(plan["titles"]) + 1, 100)
    covered = {str(c["args"].get("title", "")).lower() for c in calls}
    calls = calls[:6] + [
        {"name": "search_jobs", "args": {"title": t}, "id": f"plan-{i}", "type": "tool_call"}
        for i, t in enumerate(plan["titles"]) if t.lower() not in covered]

    found, totals = [], []
    for call in calls:
        # The model picks titles. Code sets volume, geography and dates from the plan.
        args = {**call["args"], "country": plan["country"], "where": plan["where"],
                "max_days_old": plan["max_days_old"], "max_results": per_title}
        try:
            message = search_jobs.invoke({**call, "args": args, "type": "tool_call"})
        except Exception as exc:  # e.g. the model sent malformed arguments
            errors.append(f"Skipped a bad tool call ({type(exc).__name__}).")
            continue
        found += message.artifact["postings"]
        totals.append(message.artifact["total"])
        if message.artifact["error"]:
            errors.append(message.artifact["error"])

    update = {"postings": analysis.dedupe(state["postings"] + found)[:MAX_POSTINGS], "errors": errors}
    if state["retries"] == 0:
        # Variants overlap, so take the largest single count instead of adding them.
        update["market_total"] = max(totals, default=0)
    return update


def route_after_fetch(state):
    enough = len(state["postings"]) >= min(MIN_POSTINGS, state["target"])
    if not enough and state["retries"] < MAX_RETRIES:
        return "broaden"
    if not state["postings"]:
        return "write_brief"
    posts = state["postings"]
    role = state["assessment"]["role"]
    return [Send("analyse_batch", {"role": role, "batch": posts[i:i + BATCH_SIZE]})
            for i in range(0, len(posts), BATCH_SIZE)]


def broaden(state):
    plan, attempt = dict(state["plan"]), state["retries"] + 1
    if attempt == 1:
        plan["max_days_old"] = 90
        note = "Too few postings: widened the date range from 30 to 90 days."
    elif plan["where"]:
        note = f"Still too few: widened the location from {plan['where']} to the whole country."
        plan["where"] = ""
    else:
        plan["max_days_old"] = 180
        note = "Still too few: widened the date range to 180 days."
    return {"plan": plan, "retries": attempt, "assumptions": [note]}


def analyse_batch(task):
    """Runs once per batch, in parallel. Receives the Send payload, not the full state."""
    batch = task["batch"]
    rows = [{"id": p["id"], "title": p["title"], "text": p["description"][:600]} for p in batch]
    try:
        result = structured(BatchAnalysis, prompts.ANALYSE,
                            json.dumps({"target_role": task["role"], "postings": rows}))
    except Exception as exc:  # keep the other batches
        return {"errors": [f"A batch of {len(batch)} postings was not analysed ({type(exc).__name__})."]}
    ids = {p["id"] for p in batch}
    return {"batch_results": [r.model_dump() for r in result.postings if r.id in ids]}


def write_brief(state):
    a, plan = state["assessment"], state.get("plan", {})
    results = {r["id"]: r for r in state.get("batch_results", [])}
    # Postings from a failed batch stay in demand and pay; only the model can mark one irrelevant.
    relevant = [p for p in state["postings"] if results.get(p["id"], {}).get("relevant", True)]
    analysed = [results[p["id"]] for p in relevant if p["id"] in results]
    currency = analysis.CURRENCIES.get(plan.get("country", ""), "")
    pay = analysis.salary_stats(relevant, currency)
    demand = analysis.demand_stats(relevant)
    skills = analysis.skill_counts(analysed, exclude=[a["role"], *plan.get("titles", [])])
    n = len(relevant)
    outlook, reason = analysis.hiring_outlook(state.get("market_total", 0), n, a["seniority"])

    insights = [Insight(
        finding=f"{n} relevant postings analysed; {demand['posted_last_14_days']} posted in the last 14 days.",
        confidence=analysis.confidence(n, 50, 15), postings=n)]
    if demand["top_employers"]:
        names = ", ".join(f"{name} ({count})" for name, count in demand["top_employers"][:3])
        insights.append(Insight(finding=f"Top employers: {names}.",
                                confidence=analysis.confidence(n, 50, 15), postings=n))
    if pay["disclosed"] >= MIN_PAY_SAMPLE:
        band = f"{currency} {pay['p25']:,} to {pay['p75']:,} per year"
        level = analysis.confidence(pay["disclosed"], 30, 10)
        if level == "High" and pay["disclosed_share"] < 0.3:
            level = "Medium"
        insights.append(Insight(
            finding=f"Median stated pay is {currency} {pay['median']:,} per year; middle 50% is {band}. "
                    f"{pay['disclosed_share']:.0%} of postings state pay.",
            confidence=level, postings=pay["disclosed"]))
    else:
        band = "Not enough disclosed salaries to recommend a band"
        insights.append(Insight(finding=f"Only {pay['disclosed']} postings state pay; too few to report a range.",
                                confidence="Low", postings=pay["disclosed"]))
    if skills:
        listed = ", ".join(f"{s} ({c})" for s, c in skills[:5])
        # Capped at Medium: Adzuna returns only a description snippet.
        share = skills[0][1] / len(analysed)
        level = "Medium" if len(analysed) >= 15 and share >= 0.3 else "Low"
        insights.append(Insight(finding=f"Most-named skills: {listed}.",
                                confidence=level, postings=len(analysed)))

    top = demand["top_employers"]
    if top and n and top[0][1] / n > 0.2:
        insights.append(Insight(
            finding=f"{top[0][0]} posted {top[0][1]} of {n} ads, so pay and skills lean towards one employer.",
            confidence="Medium", postings=top[0][1]))

    asked = state["assessment"]["where"]
    widened = bool(asked) and not plan.get("where") and bool(plan.get("country"))
    where = plan.get("where") or plan.get("country", "").upper() or state["request"].get("location")
    facts = json.dumps({"role": a["role"], "location": where, "outlook": outlook,
                        "findings": [i.finding for i in insights],
                        "notes": state.get("assumptions", [])})
    summary = (f"{n} relevant postings were found for {a['role']} in {where}. "
               f"Hiring outlook: {outlook}.")
    title = a["role"]
    errors = []
    note = (f"{asked} had too few postings, so these figures cover the whole country "
            f"({plan['country'].upper()}). ") if widened else ""
    if n:
        try:
            story = structured(Narrative, prompts.NARRATIVE, facts)
            title = story.suggested_title
            if analysis.unsupported_numbers(story.summary, facts):
                errors.append("Model summary had untraceable numbers; used a template instead.")
            else:
                summary = story.summary
        except Exception as exc:
            errors.append(f"Summary model failed ({type(exc).__name__}); used a template.")

    if widened:
        reason += f" This count is for {asked}; other figures are country-wide."
    if not plan.get("country"):
        insights = []
        note, summary = "", f"No search was run for {where}: the location is unknown or Adzuna does not cover it."
        reason = "No data for this location; Competitive is a placeholder, not a finding."
    brief = MarketBrief(
        summary=note + summary.replace("\u2011", "-").replace("\u2013", "-").replace("\u2014", ", "), insights=insights,
        recommendations=Recommendations(job_title=title, salary_band=band,
                                        top_skills=[s for s, _ in skills[:5]]),
        hiring_outlook=outlook, outlook_reason=reason,
        run_notes={
            "questions_and_answers": state.get("qa", []),
            "search_plan": plan,
            "postings_fetched": len(state["postings"]),
            "postings_relevant": n,
            "postings_skill_analysed": len(analysed),
            "market_total_reported_by_adzuna": state.get("market_total", 0),
            "broaden_retries": state.get("retries", 0),
            "assumptions": state.get("assumptions", []),
            "errors": state.get("errors", []) + errors,
            "evidence_urls": [p["url"] for p in relevant[:10]],
        })
    return {"brief": brief.model_dump(), "errors": errors}
