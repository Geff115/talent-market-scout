def to_markdown(brief: dict) -> str:
    rec, notes = brief["recommendations"], brief["run_notes"]
    lines = ["# Talent market brief", "", "## Summary", "", brief["summary"], "",
             "## Insights", "", "| Finding | Confidence | Postings |", "|---|---|---|"]
    lines += [f"| {i['finding'].replace('|', '/')} | {i['confidence']} | {i['postings']} |"
              for i in brief["insights"]]
    lines += ["", "## Recommendations", "",
              f"- Job title: {rec['job_title']}",
              f"- Salary band: {rec['salary_band']}",
              f"- Lead with these skills: {', '.join(rec['top_skills']) or 'not enough data'}",
              "", "## Hiring outlook", "", f"**{brief['hiring_outlook']}**: {brief['outlook_reason']}",
              "", "## Run notes", ""]
    for qa in notes["questions_and_answers"]:
        lines.append(f"- Asked: {' / '.join(qa['questions'])}")
        lines.append(f"  - Answer: {qa['answer']}")
    lines += [f"- Postings fetched: {notes['postings_fetched']}, relevant: {notes['postings_relevant']}, "
              f"skill-analysed: {notes['postings_skill_analysed']}",
              f"- Broaden retries used: {notes['broaden_retries']}"]
    lines += [f"- Assumption: {a}" for a in notes["assumptions"]]
    lines += [f"- Problem: {e}" for e in notes["errors"]]
    lines += ["", "### Sample source postings", ""] + [f"- {u}" for u in notes["evidence_urls"]]
    return "\n".join(lines) + "\n"
