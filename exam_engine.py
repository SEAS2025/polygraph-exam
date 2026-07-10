"""Exam flow state machine and question templates."""

from __future__ import annotations

import time
from typing import Callable

from analysis import PRE_QUESTION_SEC, RESPONSE_WINDOW_SEC, analyze_session, baseline_stats, compute_metrics
from models import ExamPhase, ExamSession, Question, QuestionResponse, QuestionType

BASELINE_DURATION_SEC = 30.0
BETWEEN_QUESTIONS_SEC = 8.0


def template_quick_screen(incident: str = "the incident") -> list[Question]:
  return [
    Question("Is your name __________?", QuestionType.IRRELEVANT),
    Question("Are you sitting in this chair?", QuestionType.IRRELEVANT),
    Question("During the last year, have you lied to someone you care about?", QuestionType.CONTROL),
    Question(f"Regarding {incident}, did you do it?", QuestionType.RELEVANT),
    Question("Have you ever taken anything that did not belong to you?", QuestionType.CONTROL),
    Question(f"Did you personally cause {incident}?", QuestionType.RELEVANT),
    Question("Is today Thursday?", QuestionType.IRRELEVANT),
  ]


def template_standard_cqt(incident: str = "the incident under investigation") -> list[Question]:
  return [
    Question("Is your name __________?", QuestionType.IRRELEVANT),
    Question("Are the lights on in this room?", QuestionType.IRRELEVANT),
    Question("During the past year, have you told a serious lie?", QuestionType.CONTROL),
    Question(f"Regarding {incident}, did you participate?", QuestionType.RELEVANT),
    Question("Have you ever betrayed someone who trusted you?", QuestionType.CONTROL),
    Question(f"Did you cause {incident}?", QuestionType.RELEVANT),
    Question("Do you understand these questions?", QuestionType.IRRELEVANT),
    Question("Before age 18, did you ever do something you are ashamed of?", QuestionType.CONTROL),
    Question(f"Did you conceal your involvement in {incident}?", QuestionType.RELEVANT),
    Question("Are you willing to answer these questions truthfully?", QuestionType.IRRELEVANT),
  ]


def template_guilty_knowledge(item: str = "the stolen item") -> list[Question]:
  return [
    Question("Is your name __________?", QuestionType.IRRELEVANT),
    Question(f"Was {item} hidden in a drawer?", QuestionType.RELEVANT),
    Question(f"Was {item} left in a vehicle?", QuestionType.RELEVANT),
    Question(f"Was {item} buried outside?", QuestionType.RELEVANT),
    Question(f"Was {item} thrown in a dumpster?", QuestionType.RELEVANT),
    Question("Are you seated comfortably?", QuestionType.IRRELEVANT),
  ]


TEMPLATES = {
  "Quick Screen (7 questions)": template_quick_screen,
  "Standard CQT (10 questions)": template_standard_cqt,
  "Guilty Knowledge Test (6 questions)": template_guilty_knowledge,
}


class ExamEngine:
  def __init__(self, on_phase_change: Callable[[ExamPhase, str], None] | None = None):
    self.session = ExamSession()
    self.phase = ExamPhase.IDLE
    self.current_index = -1
    self._phase_started = 0.0
    self._exam_t0 = 0.0
    self._question_asked_at = 0.0
    self._on_phase_change = on_phase_change or (lambda _p, _m: None)
    self._recording_start = 0.0
    self._current_samples: list[tuple[float, float]] = []

  def _set_phase(self, phase: ExamPhase, message: str):
    self.phase = phase
    self._phase_started = time.time()
    self._on_phase_change(phase, message)

  def start_baseline(self):
    self._exam_t0 = time.time()
    self.session.started_at = ExamSession.stamp_now()
    self._recording_start = 0.0
    self._set_phase(ExamPhase.BASELINE, f"Collecting baseline ({int(BASELINE_DURATION_SEC)}s). Subject should sit quietly.")

  def start_questions(self):
    if not self.session.questions:
      raise ValueError("No questions configured")
    if self._exam_t0 == 0.0:
      self._exam_t0 = time.time()
      self.session.started_at = ExamSession.stamp_now()
    self.current_index = -1
    self.advance_question()

  def advance_question(self):
    self.current_index += 1
    if self.current_index >= len(self.session.questions):
      self._finish()
      return
    self._recording_start = time.time() - self._exam_t0 - PRE_QUESTION_SEC
    self._current_samples = []
    q = self.session.questions[self.current_index]
    self._set_phase(
      ExamPhase.PRE_QUESTION,
      f"Question {self.current_index + 1}/{len(self.session.questions)} — preparing ({QUESTION_TYPE_LABELS_SHORT[q.qtype]})",
    )

  def tick(self, reader) -> str | None:
    """Advance timed phases. Returns current status message."""
    elapsed_phase = time.time() - self._phase_started

    if self.phase == ExamPhase.BASELINE:
      self.session.baseline_samples = reader.snapshot_since(0.0)
      if elapsed_phase >= BASELINE_DURATION_SEC:
        self._set_phase(ExamPhase.IDLE, "Baseline complete. Ready to begin questions.")
        return "Baseline complete"
      remaining = int(BASELINE_DURATION_SEC - elapsed_phase)
      return f"Baseline: {remaining}s remaining — sit quietly"

    if self.phase == ExamPhase.PRE_QUESTION:
      self._current_samples = reader.snapshot_since(max(0.0, self._recording_start))
      if elapsed_phase >= PRE_QUESTION_SEC:
        self._ask_current_question()
      return f"Pre-question baseline: {max(0, PRE_QUESTION_SEC - elapsed_phase):.0f}s"

    if self.phase == ExamPhase.QUESTION:
      self._current_samples = reader.snapshot_since(max(0.0, self._recording_start))
      if elapsed_phase >= 2.5:
        self._set_phase(ExamPhase.RESPONSE, self._question_message())
      return "Ask the question clearly, then wait"

    if self.phase == ExamPhase.RESPONSE:
      self._current_samples = reader.snapshot_since(max(0.0, self._recording_start))
      if elapsed_phase >= RESPONSE_WINDOW_SEC:
        self._store_response()
        self._set_phase(ExamPhase.BETWEEN, "Pause before next question")
      return f"Recording response: {max(0, RESPONSE_WINDOW_SEC - elapsed_phase):.0f}s"

    if self.phase == ExamPhase.BETWEEN:
      if elapsed_phase >= BETWEEN_QUESTIONS_SEC:
        self.advance_question()
      return f"Next question in {max(0, BETWEEN_QUESTIONS_SEC - elapsed_phase):.0f}s"

    return None

  def _ask_current_question(self):
    self._question_asked_at = time.time() - self._exam_t0
    q = self.session.questions[self.current_index]
    if hasattr(self, "_sim_reader") and self._sim_reader:
      stress = 800 if q.qtype == QuestionType.RELEVANT else 400 if q.qtype == QuestionType.CONTROL else 100
      self._sim_reader.set_stress(stress)
    self._set_phase(ExamPhase.QUESTION, self._question_message())

  def _question_message(self) -> str:
    q = self.session.questions[self.current_index]
    return f"[{q.qtype.value.upper()}] {q.text}"

  def _store_response(self):
    q = self.session.questions[self.current_index]
    samples = list(self._current_samples)
    response = QuestionResponse(
      question=q,
      question_index=self.current_index,
      exam_start_offset=self._question_asked_at,
      question_asked_at=self._question_asked_at,
      response_end_at=time.time() - self._exam_t0,
      samples=samples,
    )
    response.metrics = compute_metrics(samples, self._question_asked_at)
    self.session.responses.append(response)

  def _finish(self):
    self.session.completed_at = ExamSession.stamp_now()
    self.session.result = analyze_session(self.session)
    self._set_phase(ExamPhase.COMPLETE, "Exam complete. Review analysis.")

  def skip_wait(self):
    if self.phase == ExamPhase.BETWEEN:
      self.advance_question()
    elif self.phase == ExamPhase.BASELINE:
      self._set_phase(ExamPhase.IDLE, "Baseline complete. Ready to begin questions.")

  def current_question(self) -> Question | None:
    if 0 <= self.current_index < len(self.session.questions):
      return self.session.questions[self.current_index]
    return None

  def baseline_summary(self) -> dict[str, float]:
    return baseline_stats(self.session.baseline_samples)


QUESTION_TYPE_LABELS_SHORT = {
  QuestionType.IRRELEVANT: "I",
  QuestionType.CONTROL: "C",
  QuestionType.RELEVANT: "R",
  QuestionType.SYMPTOMATIC: "S",
}
