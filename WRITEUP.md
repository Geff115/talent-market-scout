# Talent Market Scout Agent: write-up

## Architecture
A typed LangGraph StateGraph with nine nodes: intake, assess, clarify, make_plan, review_plan,
fetch, broaden, analyse_batch and write_brief. State holds plain dicts and lists so it checkpoints
cleanly. batch_results, assumptions and errors use an append reducer because parallel nodes and
repeated passes write to them. Both required routing decisions are conditional edges in graph.py.

The model handles language: is the request ambiguous, which titles do employers use, which skills
does a posting name. Code handles anything a client might quote: counts, quartiles, confidence and
outlook. If the model's summary contains a number that is not in its facts, a template replaces it.

In tool calling the model starts the search. Code sets country, location, date range and volume,
and searches any planned title the model did not call.

## Human in the loop
assess decides whether to ask, and a separate clarify node calls interrupt(). A resumed node re-runs
from its first line, so keeping the pause on its own avoids repeating the LLM call. MemorySaver
stores state under a thread id and the CLI resumes with Command(resume=answer). After two unclear
answers the agent continues with its best reading and records that. --review-plan adds a second
pause to edit job titles.

## What went wrong while building
My first version assumed the model would call the search tool once per job title. gpt-oss on Groq
makes one tool call per turn, so only part of the plan was searched. The Dallas run looked short of
postings and widened to the whole US. Code now covers the missed titles, and the same request fetched 74 postings in Dallas with no widening.

## Failure modes
- Skills are badly undercounted for tech roles. Adzuna returns a short description snippet, and the
  top skill appeared in only 4 of 35 Bangalore postings and 3 of 70 Dallas postings. Treat the
  skills list as directional.
- Pay disclosure is low: 4 of 35 in Bangalore (no band reported) and 13 of 70 in Dallas.
- Results vary between runs. The model picks the job titles, and the Dallas median moved from
  USD 120,000 to USD 154,400. Pay from so few postings should not be treated as stable.
- Adzuna's ads can include training programmes and staffing firms, which can skew employers and pay.
- The outlook uses posting volume only. It knows nothing about candidate supply, and the thresholds
  are my judgement, not calibrated per country.
- The relevance filter rarely rejects anything, since search already matches on title.
- The number check catches invented digits, not wrong wording around correct ones.

## What's next
Fuller posting text from a permitted source, a LangGraph Store for preferences such as currency,
a persistent checkpointer, a small web UI, and a labelled set of requests to measure how often the
clarify decision is right.