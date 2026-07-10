"""Data models for polygraph exam sessions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class QuestionType(str, Enum):
  IRRELEVANT = "irrelevant"
  CONTROL = "control"
  RELEVANT = "relevant"
  SYMPTOMATIC = "symptomatic"


class ExamPhase(str, Enum):
  IDLE = "idle"
  BASELINE = "baseline"
  PRE_QUESTION = "pre_question"
  QUESTION = "question"
  RESPONSE = "response"
  BETWEEN = "between"
  COMPLETE = "complete"


QUESTION_TYPE_LABELS = {
  QuestionType.IRRELEVANT: "Irrelevant (I)",
  QuestionType.CONTROL: "Control (C)",
  QuestionType.RELEVANT: "Relevant (R)",
  QuestionType.SYMPTOMATIC: "Symptomatic (S)",
}


@dataclass
class Question:
  text: str
  qtype: QuestionType
  id: str = ""

  def __post_init__(self):
    if not self.id:
      self.id = f"{self.qtype.value}_{abs(hash(self.text)) % 10000:04d}"


@dataclass
class ResponseMetrics:
  baseline_ohms: float
  peak_ohms: float
  peak_delta_ohms: float
  peak_delta_pct: float
  time_to_peak_sec: float
  auc_above_baseline: float
  response_score: float = 0.0


@dataclass
class QuestionResponse:
  question: Question
  question_index: int
  exam_start_offset: float
  question_asked_at: float
  response_end_at: float
  samples: list[tuple[float, float]] = field(default_factory=list)
  metrics: ResponseMetrics | None = None


@dataclass
class ExamResult:
  overall_score: float
  relevant_scores: list[float]
  control_scores: list[float]
  significant_responses: list[str]
  conclusion: str
  confidence: str


@dataclass
class ExamSession:
  subject_name: str = ""
  case_number: str = ""
  examiner: str = ""
  notes: str = ""
  questions: list[Question] = field(default_factory=list)
  responses: list[QuestionResponse] = field(default_factory=list)
  baseline_samples: list[tuple[float, float]] = field(default_factory=list)
  started_at: str = ""
  completed_at: str = ""
  port: str = ""
  simulated: bool = False
  result: ExamResult | None = None

  def to_dict(self) -> dict[str, Any]:
    return {
      "subject_name": self.subject_name,
      "case_number": self.case_number,
      "examiner": self.examiner,
      "notes": self.notes,
      "started_at": self.started_at,
      "completed_at": self.completed_at,
      "port": self.port,
      "simulated": self.simulated,
      "questions": [{"id": q.id, "text": q.text, "type": q.qtype.value} for q in self.questions],
      "responses": [
        {
          "question_id": r.question.id,
          "question_text": r.question.text,
          "question_type": r.question.qtype.value,
          "question_index": r.question_index,
          "question_asked_at": r.question_asked_at,
          "response_end_at": r.response_end_at,
          "samples": r.samples,
          "metrics": None if r.metrics is None else {
            "baseline_ohms": r.metrics.baseline_ohms,
            "peak_ohms": r.metrics.peak_ohms,
            "peak_delta_ohms": r.metrics.peak_delta_ohms,
            "peak_delta_pct": r.metrics.peak_delta_pct,
            "time_to_peak_sec": r.metrics.time_to_peak_sec,
            "auc_above_baseline": r.metrics.auc_above_baseline,
            "response_score": r.metrics.response_score,
          },
        }
        for r in self.responses
      ],
      "baseline_samples": self.baseline_samples,
      "result": None if self.result is None else {
        "overall_score": self.result.overall_score,
        "relevant_scores": self.result.relevant_scores,
        "control_scores": self.result.control_scores,
        "significant_responses": self.result.significant_responses,
        "conclusion": self.result.conclusion,
        "confidence": self.result.confidence,
      },
    }

  @staticmethod
  def stamp_now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
