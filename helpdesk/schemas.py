"""JSON contracts for every model call. Small models drift from formats, so every output is
validated against one of these and retried with the validation error when it fails."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

TOOL_NAMES = ["search_guides", "read_guide", "browse_topic", "emi_calculator", "deposit_calculator",
              "check_service_status", "connect_to_agent", "check_transaction", "analyze_incident", "search_logs", "account_summary"]


class Step(BaseModel):
    tool: str
    args: dict = Field(default_factory=dict)
    purpose: str = ""

    @field_validator("tool")
    @classmethod
    def known_tool(cls, value):
        if value not in TOOL_NAMES:
            raise ValueError(f"unknown tool '{value}'. Use one of: {', '.join(TOOL_NAMES)}")
        return value


class Plan(BaseModel):
    intent: Literal["answer", "refuse", "escalate", "clarify"]
    reason: str = ""
    sub_questions: list[str] = Field(default_factory=list, max_length=4)
    steps: list[Step] = Field(default_factory=list, max_length=6)


class Selection(BaseModel):
    """Executor decision after a search: which guides are worth reading."""
    read: list[str] = Field(default_factory=list, max_length=3)
    reason: str = ""


class Answer(BaseModel):
    answer: str = Field(min_length=1)
    citations: list[int] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0, le=1)


class Critique(BaseModel):
    verdict: Literal["pass", "revise"]
    issues: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list, max_length=3)


class BaselineAnswer(BaseModel):
    """Single-prompt baseline output (Week 1)."""
    answer: str
    citations: list[int] = Field(default_factory=list)
    refused: bool = False


class JudgeScore(BaseModel):
    correctness: int = Field(ge=1, le=5)
    groundedness: int = Field(ge=1, le=5)
    rationale: str = ""


SCHEMAS = {"plan": Plan, "select": Selection, "answer": Answer, "critique": Critique,
           "baseline": BaselineAnswer, "judge": JudgeScore}
