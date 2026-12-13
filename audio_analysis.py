from dataclasses import dataclass
from io import BytesIO

import librosa
import soundfile
from librosa.util.exceptions import ParameterError


@dataclass(frozen=True)
class AudioAnalysis:
    duration_seconds: float
    tempo_bpm: float | None
    beat_times: tuple[float, ...]


class AudioReadError(Exception):
    """The selected file could not be decoded as audio."""


def analyze_audio(track_data: bytes) -> AudioAnalysis:
    try:
        with soundfile.SoundFile(BytesIO(track_data)) as source:
            duration_seconds = source.frames / source.samplerate
            if source.frames == 0:
                raise AudioReadError("В файле нет звуковых данных.")
            samples, sample_rate = librosa.load(source, sr=22_050, mono=True)

        # A smaller signal cannot fill the default analysis window.
        if samples.size < 2048:
            return AudioAnalysis(duration_seconds, None, ())

        tempo, beats = librosa.beat.beat_track(y=samples, sr=sample_rate, units="time")
    except (soundfile.SoundFileError, ParameterError) as error:
        raise AudioReadError("Не удалось прочитать аудио. Попробуйте другой MP3 или WAV.") from error

    if not beats.size:
        return AudioAnalysis(duration_seconds, None, ())

    return AudioAnalysis(duration_seconds, tempo.item(), tuple(beats.tolist()))
