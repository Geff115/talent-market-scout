"""Run the agent: python cli.py "Data Analyst" "Bangalore" """
import argparse
import json
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langgraph.types import Command

from talent_scout.graph import build_graph
from talent_scout.render import to_markdown


def ask(payload: dict, log: list) -> str:
    if payload["type"] == "clarify":
        print("\nI need a bit more detail:")
        for i, q in enumerate(payload["questions"], 1):
            print(f"  {i}. {q}")
    else:
        print("\nSearch plan:", json.dumps(payload["plan"], indent=2))
        print("Press Enter to approve, or type job titles separated by commas.")
    answer = input("> ")
    log.append({**payload, "answer": answer})
    return answer


def main():
    parser = argparse.ArgumentParser(description="Talent Market Scout Agent")
    parser.add_argument("role")
    parser.add_argument("location", nargs="?", default="")
    parser.add_argument("--seniority")
    parser.add_argument("--work-mode", choices=["remote", "hybrid", "on-site"])
    parser.add_argument("--currency")
    parser.add_argument("--details")
    parser.add_argument("--target", type=int, default=100, help="postings to aim for (30-300)")
    parser.add_argument("--review-plan", action="store_true", help="pause to approve the search plan")
    parser.add_argument("--out", default="out", help="folder for brief.json and brief.md")
    args = parser.parse_args()
    load_dotenv()

    request = {k: getattr(args, k) for k in
               ("role", "location", "seniority", "work_mode", "currency", "details")}
    graph = build_graph()
    # max_concurrency limits parallel batches so free-tier rate limits are respected.
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "max_concurrency": 2}
    log = []
    result = graph.invoke({"request": request, "target": args.target,
                           "review_plan": args.review_plan}, config)
    while "__interrupt__" in result:
        answer = ask(result["__interrupt__"][0].value, log)
        result = graph.invoke(Command(resume=answer), config)

    brief = result["brief"]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "brief.json").write_text(json.dumps(brief, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "brief.md").write_text(to_markdown(brief), encoding="utf-8")
    (out / "questions.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    # Evidence file: every figure in the brief can be checked against these rows.
    skills = {r["id"]: r["skills"] for r in result.get("batch_results", [])}
    keep = ("id", "title", "company", "location", "created", "salary_min", "salary_max",
            "salary_is_predicted", "url")
    rows = [{**{k: p[k] for k in keep}, "skills": skills.get(p["id"], [])}
            for p in result.get("postings", [])]
    (out / "postings.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n" + to_markdown(brief))
    print(f"Saved to {out}/")


if __name__ == "__main__":
    main()
