"""Output schemas the model must satisfy. Anything that fails validation is discarded."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AIHypothesis(BaseModel):
    statement: str = Field(max_length=500)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[int] = Field(default_factory=list, max_length=10)
    next_step: str = Field(default="", max_length=300)


class InvestigationAI(BaseModel):
    summary: str = Field(max_length=900)
    hypotheses: list[AIHypothesis] = Field(max_length=5)


class ChangeConcern(BaseModel):
    file: str = Field(max_length=300)
    concern: str = Field(max_length=400)


class ChangeInterpretationAI(BaseModel):
    summary: str = Field(max_length=800)
    behavioural_concerns: list[ChangeConcern] = Field(max_length=8)


class ProposalAI(BaseModel):
    title: str = Field(max_length=160)
    type: str = Field(pattern="^(browser|api)$")
    preconditions: list[str] = Field(default_factory=list, max_length=6)
    expected: list[str] = Field(min_length=1, max_length=8)
    test_data: dict[str, Any] = Field(default_factory=dict)
    steps: list[dict[str, Any]] = Field(min_length=1, max_length=40)
    code_draft: str = Field(default="", max_length=6000)


class ProposalsAI(BaseModel):
    proposals: list[ProposalAI] = Field(min_length=1, max_length=5)


class RunSummaryAI(BaseModel):
    summary: str = Field(max_length=900)
    recommendations: list[str] = Field(max_length=6)
