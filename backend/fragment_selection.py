from dataclasses import dataclass
from io import BytesIO

import numpy as np
import librosa
import soundfile

from .audio_analysis import AudioAnalysis, AudioReadError


@dataclass(frozen=True)
class AudioFragment:
    start_seconds: float
    end_seconds: float

    def samples_from(self, analysis: AudioAnalysis) -> np.ndarray:
        start = round(self.start_seconds * analysis.sample_rate)
        end = round(self.end_seconds * analysis.sample_rate)
        return analysis.samples[start:end]


def select_fragment(analysis: AudioAnalysis, target_seconds: float) -> AudioFragment:
    samples = analysis.samples
    rate = analysis.sample_rate
    duration = min(analysis.duration_seconds, samples.size / rate)
    if duration <= target_seconds:
        return AudioFragment(0.0, duration)

    hop = round(rate * 0.1)
    blocks = np.arange(0, samples.size, hop)
    block_lengths = np.minimum(hop, samples.size - blocks)
    block_power = np.add.reduceat(np.square(samples), blocks, dtype=np.float64)
    energy = np.sqrt(block_power / block_lengths)
    window_size = max(1, round(target_seconds * rate / hop))
    cumulative = np.concatenate(([0.0], np.cumsum(energy)))
    window_energy = cumulative[window_size:] - cumulative[:-window_size]
    starts = np.minimum(blocks[:window_energy.size] / rate, duration - target_seconds)

    onset_envelope = librosa.onset.onset_strength(
        y=samples,
        sr=rate,
        hop_length=round(rate * 0.1),
    )
    if onset_envelope.size:
        changes = np.diff(onset_envelope, prepend=onset_envelope[0])
        changes = np.maximum(0, changes)
        onset_times = np.arange(changes.size) * 0.1
        first_change = np.searchsorted(onset_times, starts)
        last_change = np.searchsorted(onset_times, starts + target_seconds)
        impulse_score = np.array(
            [changes[first:last].sum() for first, last in zip(first_change, last_change)],
            dtype=np.float64,
        )
    else:
        impulse_score = np.zeros_like(window_energy)

    # Prefer moments with a sustained, mid-range harmonic layer. This is a
    # lightweight vocal-activity estimate: it favors singing over drum-only
    # breaks, but cannot reliably distinguish a voice from a lead instrument.
    stft_hop = max(1, round(rate * 0.01))
    spectrum = librosa.stft(samples, n_fft=2048, hop_length=stft_hop)
    harmonic, percussive = librosa.decompose.hpss(spectrum, margin=2.0)
    frequencies = librosa.fft_frequencies(sr=rate, n_fft=2048)
    voice_band = (frequencies >= 250) & (frequencies <= 3800)
    harmonic_power = np.square(np.abs(harmonic), dtype=np.float64)
    percussive_power = np.square(np.abs(percussive), dtype=np.float64)
    band_harmonic = harmonic_power[voice_band].sum(axis=0)
    band_total = band_harmonic + percussive_power[voice_band].sum(axis=0) + 1e-12
    all_harmonic = harmonic_power.sum(axis=0) + 1e-12
    frame_likelihood = np.sqrt(band_harmonic / band_total) * np.sqrt(band_harmonic / all_harmonic)
    frame_times = librosa.frames_to_time(
        np.arange(frame_likelihood.size), sr=rate, hop_length=stft_hop
    )
    frame_buckets = np.minimum((frame_times / 0.1).astype(int), energy.size - 1)
    vocal_activity = np.bincount(
        frame_buckets, weights=frame_likelihood, minlength=energy.size
    )[: energy.size]
    frame_counts = np.bincount(frame_buckets, minlength=energy.size)[: energy.size]
    vocal_activity /= np.maximum(frame_counts, 1)
    voice_peak = float(np.percentile(vocal_activity, 95)) if vocal_activity.size else 0.0
    if voice_peak > 1e-8:
        vocal_activity = np.clip(vocal_activity / voice_peak, 0.0, 1.0)

    vocal_cumulative = np.concatenate(([0.0], np.cumsum(vocal_activity)))
    vocal_window = vocal_cumulative[window_size:] - vocal_cumulative[:-window_size]
    vocal_window /= window_size

    energy_peak = float(window_energy.max()) or 1.0
    impulse_peak = float(impulse_score.max()) or 1.0
    has_vocal_like_activity = float(vocal_activity.max(initial=0.0)) >= 0.25
    if has_vocal_like_activity:
        scores = (
            0.55 * vocal_window
            + 0.25 * window_energy / energy_peak
            + 0.20 * impulse_score / impulse_peak
        )
    else:
        scores = 0.5 * window_energy / energy_peak + 0.5 * impulse_score / impulse_peak
    start = float(starts[np.argmax(scores)])
    return AudioFragment(start, min(duration, start + target_seconds))


def make_fragment_preview(analysis: AudioAnalysis, fragment: AudioFragment) -> bytes:
    output = BytesIO()
    try:
        soundfile.write(
            output, fragment.samples_from(analysis), analysis.sample_rate, format="WAV", subtype="PCM_16"
        )
    except soundfile.SoundFileError as error:
        raise AudioReadError("Не удалось подготовить фрагмент для прослушивания.") from error
    return output.getvalue()
