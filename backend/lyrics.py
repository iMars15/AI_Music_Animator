"""Local lyric transcription and word-level timing for rendered clips."""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import librosa
import numpy as np

from .audio_analysis import AudioAnalysis
from .fragment_selection import AudioFragment


MODEL_NAME = "small"


@dataclass(frozen=True)
class LyricWord:
    text: str
    start_seconds: float
    end_seconds: float


@lru_cache(maxsize=1)
def _load_model():
    from faster_whisper import WhisperModel

    model_dir = Path(
        os.environ.get(
            "AI_MUSIC_ANIMATOR_MODEL_DIR",
            str(Path(__file__).resolve().parents[1] / ".tools" / "whisper-models"),
        )
    )
    return WhisperModel(
        MODEL_NAME,
        device="cpu",
        compute_type="int8",
        cpu_threads=max(1, min(6, os.cpu_count() or 2)),
        download_root=str(model_dir),
    )


def transcribe_lyrics(
    analysis: AudioAnalysis, fragment: AudioFragment
) -> tuple[LyricWord, ...]:
    """Transcribe the selected excerpt locally and return timed lyric words."""
    excerpt = fragment.samples_from(analysis)
    if excerpt.size < int(2.5 * analysis.sample_rate):
        return ()
    audio_16k = librosa.resample(
        excerpt.astype(np.float32), orig_sr=analysis.sample_rate, target_sr=16_000
    )
    model = _load_model()
    segments, _info = model.transcribe(
        audio_16k,
        beam_size=5,
        best_of=5,
        temperature=0.0,
        condition_on_previous_text=False,
        word_timestamps=True,
        vad_filter=False,
    )

    words: list[LyricWord] = []
    for segment in segments:
        if segment.no_speech_prob > 0.78 or segment.avg_logprob < -1.5:
            continue
        segment_words = segment.words or ()
        normalized = [
            re.sub(r"[^\w]+", "", word.word.casefold())
            for word in segment_words
        ]
        normalized = [word for word in normalized if word]
        repetitions = Counter(normalized)
        if (
            len(normalized) >= 8
            and len(repetitions) <= 3
            and max(repetitions.values(), default=0) >= 8
        ):
            # Whisper can confidently loop phrases such as "subtitles" over
            # instrumental music. Drop these degenerate music hallucinations.
            continue
        for word in segment_words:
            text = word.word.strip()
            start = max(0.0, float(word.start))
            end = min(fragment.end_seconds - fragment.start_seconds, float(word.end))
            if text and end > start and word.probability >= 0.12:
                words.append(LyricWord(text, start, end))
    return tuple(words)
