"""Pydantic schemas for every LLM output, plus the graph state."""
import operator
from typing import Annotated, Literal, Optional, TypedDict

from pydantic import BaseModel, Field


class Assessment(BaseModel):
    """Is the hiring request specific enough to search?"""
    is_clear: bool
    questions: list[str] = Field(description="1-3 targeted questions if unclear, else empty")
    role: str = Field(description="Job title, as specific as the request allows")
    where: str = Field(description="City or state to search. Empty string means the whole country")
    country: str = Field(description="Two-letter Adzuna country code, or empty if unknown or unsupported")
    seniority: Optional[str]
    assumptions: list[str]


class SearchPlan(BaseModel):
    title_variants: list[str] = Field(description="2-4 job titles employers use for this role")


class PostingSkills(BaseModel):
    id: str
    relevant: bool = Field(description="False if the posting is for a different occupation")
    skills: list[str] = Field(description="Skills explicitly named in the text. Empty if none")


class BatchAnalysis(BaseModel):
    postings: list[PostingSkills]


class Narrative(BaseModel):
    summary: str = Field(description="2-3 sentences using only the supplied facts")
    suggested_title: str


class Insight(BaseModel):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    postings: int


class Recommendations(BaseModel):
    job_title: str
    salary_band: str
    top_skills: list[str]


class MarketBrief(BaseModel):
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    outlook_reason: str
    run_notes: dict


class ScoutState(TypedDict, total=False):
    request: dict          # raw intake: role, location, seniority, work_mode, currency, details
    review_plan: bool      # pause for plan approval?
    target: int            # how many postings to aim for
    qa: list               # [{"questions": [...], "answer": "..."}]
    assessment: dict       # latest Assessment
    plan: dict             # titles, where, country, max_days_old
    postings: list         # deduplicated postings
    retries: int           # broaden attempts used (max 2)
    market_total: int      # Adzuna's match count for the first, un-broadened search
    batch_results: Annotated[list, operator.add]  # reducer: parallel batches append
    assumptions: Annotated[list, operator.add]
    errors: Annotated[list, operator.add]
    brief: dict
