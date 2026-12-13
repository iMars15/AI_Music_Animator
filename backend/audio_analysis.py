from dataclasses import dataclass
from io import BytesIO

import librosa
import numpy as np
import soundfile
from librosa.util.exceptions import ParameterError


@dataclass(frozen=True)
class AudioAnalysis:
    duration_seconds: float
    tempo_bpm: float | None
    beat_times: tuple[float, ...]
    samples: np.ndarray
    sample_rate: int
    rhythmic_strength: float
    onset_times: tuple[float, ...] = ()


class AudioReadError(Exception):
    """The selected file could not be decoded as audio."""


def analyze_audio(track_data: bytes) -> AudioAnalysis:
    try:
        with soundfile.SoundFile(BytesIO(track_data)) as source:
            duration_seconds = source.frames / source.samplerate
            if source.frames == 0:
                raise AudioReadError("В файле нет звуковых данных.")
            samples = source.read(dtype="float32", always_2d=True).mean(axis=1)
            original_rate = source.samplerate
        sample_rate = 22_050
        samples = librosa.resample(samples, orig_sr=original_rate, target_sr=sample_rate)

        # A smaller signal cannot fill the default analysis window.
        if samples.size < 2048:
            return AudioAnalysis(duration_seconds, None, (), samples, sample_rate, 0.0)

        hop_length = 512
        onset_envelope = librosa.onset.onset_strength(
            y=samples, sr=sample_rate, hop_length=hop_length
        )
        onset_frames = librosa.onset.onset_detect(
            onset_envelope=onset_envelope,
            sr=sample_rate,
            hop_length=hop_length,
            wait=round(0.15 * sample_rate / hop_length),
        )
        # Peak picking normalizes the envelope, so discard tiny changes in the original scale.
        onset_frames = onset_frames[onset_envelope[onset_frames] >= 0.25]
        raw_tempo, beats = librosa.beat.beat_track(
            onset_envelope=onset_envelope,
            sr=sample_rate,
            hop_length=hop_length,
            units="time",
        )
    except (soundfile.SoundFileError, ParameterError) as error:
        raise AudioReadError("Не удалось прочитать аудио. Попробуйте другой MP3 или WAV.") from error

    onset_times = tuple((onset_frames * hop_length / sample_rate).tolist())
    if not beats.size:
        return AudioAnalysis(duration_seconds, None, (), samples, sample_rate, 0.0, onset_times)

    raw_tempo = float(raw_tempo.item())
    rhythmic_strength = float(np.sqrt(np.mean(onset_envelope**2)))
    if rhythmic_strength < 0.04:
        return AudioAnalysis(duration_seconds, None, (), samples, sample_rate, rhythmic_strength, onset_times)

    tempo = raw_tempo
    autocorrelation = librosa.autocorrelate(onset_envelope)
    if raw_tempo > 0 and autocorrelation.size > 1:
        dominant_period = sample_rate * 60 / raw_tempo / hop_length
        candidate_periods = []
        for multiplier in (0.5, 1.0, 2.0):
            period = round(dominant_period * multiplier)
            if 1 <= period < autocorrelation.size:
                candidate_periods.append(period)
        if candidate_periods:
            period = max(candidate_periods, key=lambda value: autocorrelation[value])
            tempo = 60 * sample_rate / (period * hop_length)

    return AudioAnalysis(
        duration_seconds, tempo, tuple(beats.tolist()), samples, sample_rate, rhythmic_strength, onset_times
    )
