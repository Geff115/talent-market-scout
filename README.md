# Talent Market Scout Agent

A LangGraph agent that turns a hiring request into a market brief built from real job postings
(Adzuna): demand, pay, skills, recommendations and a hiring outlook, as JSON and Markdown.

## Setup

Python 3.10 or newer.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # add your Adzuna and Groq keys
```

## Run

```bash
python cli.py "Data Analyst" "Bangalore" --out samples/clear
python cli.py "Engineer" "Texas" --out samples/ambiguous
python cli.py "ML Engineer" "London" --seniority senior --review-plan
pytest
```

Options: `--seniority`, `--work-mode`, `--currency`, `--details`, `--target` (30 to 300), `--review-plan`.

## Graph

```
intake -> assess --unclear--> clarify (interrupt) -> assess
                 --clear----> make_plan -> [review_plan (interrupt)] -> fetch
fetch  --too few, retries < 2--> broaden -> fetch
       --otherwise-------------> analyse_batch (one Send per 25 postings) -> write_brief
       --no postings-----------> write_brief
```

## Who decides what

- The model judges ambiguity, suggests title variants, calls `search_jobs`, extracts skills and writes the summary.
- Code does routing, deduplication, pay statistics, skill counts, confidence tags and the outlook.

## Confidence and outlook rules

| Insight | High | Medium | Low |
|---|---|---|---|
| Demand and employers | 50+ postings | 15 to 49 | under 15 |
| Pay | 30+ disclosed and share 30%+ | 10+ disclosed | under 10 |
| Skills | never | 15+ postings | under 15 |

Outlook uses the number of matching postings in the first search: 2000+ is Hard to fill
(500+ for senior roles), 200 to 1999 is Competitive, under 200 is Favourable. Under 10 matches in the
requested location, or under 10 relevant postings, gives Competitive as a cautious default. These thresholds are judgement calls, not calibrated.

## Known limitations

- Adzuna returns only a short description snippet, so skill counts are lower bounds.
- Covers only Adzuna's countries. For other places the brief says no search was run.
- Outlook measures demand only. It has no data on candidate supply.
- Pay period is guessed from the size of the number. There is no currency conversion.
- Employer-stated pay is often sparse. Adzuna's predicted salaries are excluded.
- Work mode is recorded but not filtered.
- Memory is in-process only, so a paused run is lost if the program exits.

- No salary band is given from fewer than 5 stated salaries.
- `gpt-oss` on Groq makes one tool call per turn, so code searches any planned title the model skips.
