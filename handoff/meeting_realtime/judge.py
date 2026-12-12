"""Realtime lightweight LLM-call gating judge powered by MediaPipe Decision Maker."""

from collections import deque
import os
from pathlib import Path
import threading
import time
from typing import Deque, Dict, List, Mapping, Optional, Sequence, Tuple, Union

os.environ.setdefault("MPLCONFIGDIR", "/tmp/mplconfig")

from mediapipe.tasks.python import BaseOptions, decision

from .config import (
    AUTO_GRAY_ZONE_LOW,
    CONTEXT_WINDOW,
    DEFAULT_B3_THRESHOLD,
    DEFAULT_MODEL_PATH,
    TASK_A_CRITERIA,
    TASK_A_INSTRUCTIONS,
    TASK_B3_CONDITIONS,
    format_context,
    has_context_trigger,
    looks_like_pure_ack,
)
from .schemas import ChunkInput, JudgeResult, normalize_chunk


class RealtimeJudge:
    """Thread-safe MediaPipe DecisionMaker wrapper for B3 + conditional C1 gating."""

    def __init__(
        self,
        model_path: Union[str, Path] = DEFAULT_MODEL_PATH,
        threshold: float = DEFAULT_B3_THRESHOLD,
        thresholds: Optional[Mapping[str, float]] = None,
        context_mode: str = "auto",
        lang: str = "ko",
        include_type: bool = False,
        context_window: int = CONTEXT_WINDOW,
        prewarm: bool = True,
    ) -> None:
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Model file not found: {self.model_path}. "
                "Run `python download_model.py` first."
            )
        if context_mode not in ("auto", "c0", "c1"):
            raise ValueError(f"Unsupported context_mode={context_mode!r}. Use 'auto', 'c0', or 'c1'.")
        if lang not in ("ko", "en"):
            raise ValueError(f"Unsupported lang={lang!r}. Use 'ko' or 'en'.")

        self.threshold = float(threshold)
        self.thresholds: Dict[str, float] = {
            k: self.threshold for k in TASK_B3_CONDITIONS[lang]
        }
        if thresholds:
            self.thresholds.update({k: float(v) for k, v in thresholds.items()})

        self.context_mode = context_mode
        self.lang = lang
        self.include_type = include_type
        self.context_window = max(1, int(context_window))
        self._history: Deque[str] = deque(maxlen=self.context_window)
        self._lock = threading.Lock()
        self._type_prewarmed = False

        dm_opts = decision.DecisionMakerOptions(
            base_options=BaseOptions(model_asset_path=str(self.model_path)),
            max_num_tokens=4096,
        )
        self._decision_maker = decision.DecisionMaker.create_from_options(dm_opts)

        self._b3_schema: Dict[str, decision.BooleanQuestion] = {
            key: decision.BooleanQuestion(
                condition=cond_text,
                threshold=self.thresholds[key],
            )
            for key, cond_text in TASK_B3_CONDITIONS[lang].items()
        }
        self._task_a_question = decision.ChoiceQuestion(
            criteria=TASK_A_CRITERIA[lang],
            instructions=TASK_A_INSTRUCTIONS[lang],
        )

        if prewarm:
            self._decision_maker.prewarm_schema(self._b3_schema)
            if include_type:
                self._decision_maker.prewarm(self._task_a_question)
                self._type_prewarmed = True

    def _eval_b3(
        self, input_text: str
    ) -> Tuple[bool, float, Dict[str, float], List[str], float]:
        t0 = time.perf_counter()
        schema_res = self._decision_maker.evaluate_schema(input_text, self._b3_schema)
        latency_ms = (time.perf_counter() - t0) * 1000

        probs: Dict[str, float] = {}
        triggered: List[str] = []
        for key in self._b3_schema:
            prob = round(float(schema_res[key].probability_true), 4)
            probs[key] = prob
            if prob >= self.thresholds[key]:
                triggered.append(key)

        max_prob = max(probs.values()) if probs else 0.0
        return bool(triggered), max_prob, probs, triggered, latency_ms

    def judge(
        self,
        chunk: ChunkInput,
        prev_texts: Optional[Sequence[str]] = None,
        context_mode: Optional[str] = None,
        include_type: Optional[bool] = None,
    ) -> JudgeResult:
        """Judge whether the chunk needs downstream LLM + RAG analysis."""
        item = normalize_chunk(chunk)
        mode = context_mode or self.context_mode
        if mode not in ("auto", "c0", "c1"):
            raise ValueError(f"Unsupported context_mode={mode!r}. Use 'auto', 'c0', or 'c1'.")
        want_type = self.include_type if include_type is None else include_type

        with self._lock:
            if self._decision_maker is None:
                raise RuntimeError("RealtimeJudge is closed.")

            history = (
                list(prev_texts)[-self.context_window :]
                if prev_texts is not None
                else list(self._history)
            )
            has_history = bool(history)

            total_ms = 0.0
            used_context = "c0"
            context_reason = "c0_default"

            if mode == "c0":
                should_analyze, max_prob, probs, triggered, dt = self._eval_b3(item.text)
                total_ms += dt
                context_reason = "forced_c0"

            elif mode == "c1":
                if has_history:
                    c1_text = format_context(item.text, history, lang=self.lang)
                    should_analyze, max_prob, probs, triggered, dt = self._eval_b3(c1_text)
                    total_ms += dt
                    used_context = "c1"
                    context_reason = "forced_c1"
                else:
                    should_analyze, max_prob, probs, triggered, dt = self._eval_b3(item.text)
                    total_ms += dt
                    context_reason = "no_history"

            else:  # mode == "auto"
                if has_history and has_context_trigger(item.text) and not looks_like_pure_ack(item.text):
                    c1_text = format_context(item.text, history, lang=self.lang)
                    should_analyze, max_prob, probs, triggered, dt = self._eval_b3(c1_text)
                    total_ms += dt
                    used_context = "c1"
                    context_reason = "anaphora_or_short"
                else:
                    should_analyze, max_prob, probs, triggered, dt = self._eval_b3(item.text)
                    total_ms += dt
                    if (
                        not should_analyze
                        and has_history
                        and max_prob >= AUTO_GRAY_ZONE_LOW
                        and not looks_like_pure_ack(item.text)
                    ):
                        c1_text = format_context(item.text, history, lang=self.lang)
                        should_analyze, max_prob, probs, triggered, dt2 = self._eval_b3(c1_text)
                        total_ms += dt2
                        used_context = "c1"
                        context_reason = "borderline_retry"
                    elif not has_history:
                        context_reason = "no_history"

            utterance_type: Optional[str] = None
            utterance_type_probs: Optional[Dict[str, float]] = None
            if want_type:
                if not self._type_prewarmed:
                    self._decision_maker.prewarm(self._task_a_question)
                    self._type_prewarmed = True
                t_type = time.perf_counter()
                type_res = self._decision_maker.evaluate_choice(item.text, self._task_a_question)
                total_ms += (time.perf_counter() - t_type) * 1000
                utterance_type = type_res.selected_key
                utterance_type_probs = {
                    k: round(float(v), 4) for k, v in type_res.probabilities.items()
                }

            if prev_texts is None:
                self._history.append(item.text)

        return JudgeResult(
            text=item.text,
            should_analyze=should_analyze,
            decision="ANALYZE" if should_analyze else "SKIP",
            max_probability=max_prob,
            condition_probs=probs,
            triggered_conditions=triggered,
            used_context=used_context,
            context_reason=context_reason,
            latency_ms=round(total_ms, 2),
            utterance_type=utterance_type,
            utterance_type_probs=utterance_type_probs,
            chunk_id=item.chunk_id,
            timestamp=item.timestamp,
            speaker=item.speaker,
        )

    def reset(self) -> None:
        """Clear internal recent-utterance buffer for a new meeting session."""
        with self._lock:
            self._history.clear()

    def close(self) -> None:
        with self._lock:
            if getattr(self, "_decision_maker", None) is not None:
                self._decision_maker.close()
                self._decision_maker = None

    def __enter__(self) -> "RealtimeJudge":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
