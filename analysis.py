"""GSR response analysis for polygraph exam questions."""

from __future__ import annotations

import statistics
from typing import Iterable

from models import ExamResult, ExamSession, QuestionResponse, QuestionType, ResponseMetrics

PRE_QUESTION_SEC = 3.0
RESPONSE_WINDOW_SEC = 15.0
SIGNIFICANCE_RATIO = 1.35
MIN_CONTROL_DELTA_OHMS = 150.0


def _interp_value(samples: list[tuple[float, float]], t: float) -> float | None:
  if not samples:
    return None
  if t <= samples[0][0]:
    return samples[0][1]
  if t >= samples[-1][0]:
    return samples[-1][1]
  for (t0, v0), (t1, v1) in zip(samples, samples[1:]):
    if t0 <= t <= t1:
      if t1 == t0:
        return v0
      frac = (t - t0) / (t1 - t0)
      return v0 + frac * (v1 - v0)
  return samples[-1][1]


def _window_samples(
  samples: list[tuple[float, float]],
  t_start: float,
  t_end: float,
) -> list[tuple[float, float]]:
  return [(t, v) for t, v in samples if t_start <= t <= t_end]


def compute_metrics(
  samples: list[tuple[float, float]],
  question_asked_at: float,
  pre_sec: float = PRE_QUESTION_SEC,
  response_sec: float = RESPONSE_WINDOW_SEC,
) -> ResponseMetrics | None:
  if len(samples) < 5:
    return None

  pre_start = question_asked_at - pre_sec
  response_end = question_asked_at + response_sec
  pre = _window_samples(samples, pre_start, question_asked_at)
  response = _window_samples(samples, question_asked_at, response_end)
  if not pre or not response:
    return None

  baseline = statistics.fmean(v for _, v in pre)
  peak_t, peak_v = max(response, key=lambda p: p[1])
  peak_delta = peak_v - baseline
  peak_delta_pct = (peak_delta / baseline * 100.0) if baseline else 0.0
  time_to_peak = max(0.0, peak_t - question_asked_at)

  auc = 0.0
  for (t0, v0), (t1, _) in zip(response, response[1:]):
    dt = t1 - t0
    if dt <= 0:
      continue
    avg_above = max(0.0, ((v0 - baseline) + (max(v0, _interp_value(response, t1) or v0) - baseline)) / 2.0)
    auc += avg_above * dt

  return ResponseMetrics(
    baseline_ohms=baseline,
    peak_ohms=peak_v,
    peak_delta_ohms=peak_delta,
    peak_delta_pct=peak_delta_pct,
    time_to_peak_sec=time_to_peak,
    auc_above_baseline=auc,
  )


def score_response(metrics: ResponseMetrics, control_mean_delta: float | None) -> float:
  if control_mean_delta and control_mean_delta > MIN_CONTROL_DELTA_OHMS:
    return metrics.peak_delta_ohms / control_mean_delta
  return metrics.peak_delta_ohms / max(MIN_CONTROL_DELTA_OHMS, metrics.baseline_ohms * 0.01)


def analyze_session(session: ExamSession) -> ExamResult:
  control_deltas: list[float] = []
  relevant_deltas: list[float] = []
  significant: list[str] = []

  for response in session.responses:
    if response.metrics is None:
      response.metrics = compute_metrics(
        response.samples,
        response.question_asked_at,
      )
    if response.metrics is None:
      continue
    if response.question.qtype == QuestionType.CONTROL:
      control_deltas.append(response.metrics.peak_delta_ohms)
    elif response.question.qtype == QuestionType.RELEVANT:
      relevant_deltas.append(response.metrics.peak_delta_ohms)

  control_mean = statistics.fmean(control_deltas) if control_deltas else None
  control_scores: list[float] = []
  relevant_scores: list[float] = []

  for response in session.responses:
    if response.metrics is None:
      continue
    score = score_response(response.metrics, control_mean)
    response.metrics.response_score = score
    if response.question.qtype == QuestionType.CONTROL:
      control_scores.append(score)
    elif response.question.qtype == QuestionType.RELEVANT:
      relevant_scores.append(score)
      if score >= SIGNIFICANCE_RATIO:
        significant.append(response.question.text)

  if relevant_scores and control_scores:
    overall = statistics.fmean(relevant_scores) / max(0.01, statistics.fmean(control_scores))
  elif relevant_scores:
    overall = statistics.fmean(relevant_scores)
  else:
    overall = 0.0

  conclusion, confidence = _interpret(overall, len(relevant_scores), len(significant))
  return ExamResult(
    overall_score=overall,
    relevant_scores=relevant_scores,
    control_scores=control_scores,
    significant_responses=significant,
    conclusion=conclusion,
    confidence=confidence,
  )


def _interpret(overall: float, relevant_count: int, significant_count: int) -> tuple[str, str]:
  if relevant_count == 0:
    return "Insufficient relevant questions for comparison.", "low"

  ratio = significant_count / relevant_count
  if overall >= 1.5 and ratio >= 0.5:
    return (
      "Elevated GSR responses on relevant questions relative to controls. "
      "Further review recommended.",
      "moderate",
    )
  if overall >= 1.2 and significant_count > 0:
    return (
      "Some elevated GSR activity on relevant questions. Inconclusive pattern.",
      "low",
    )
  if overall < 1.0:
    return (
      "Relevant-question GSR responses are within or below control-question range.",
      "moderate",
    )
  return (
    "Mixed GSR pattern. No strong relevant-vs-control separation detected.",
    "low",
  )


def baseline_stats(samples: Iterable[tuple[float, float]]) -> dict[str, float]:
  values = [v for _, v in samples]
  if not values:
    return {"mean": 0.0, "std": 0.0, "min": 0.0, "max": 0.0}
  mean = statistics.fmean(values)
  std = statistics.pstdev(values) if len(values) > 1 else 0.0
  return {"mean": mean, "std": std, "min": min(values), "max": max(values)}
