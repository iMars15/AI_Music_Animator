"""HTTP API used by the Vue client; audio processing stays in Python."""

from __future__ import annotations

import os
from pathlib import Path
from threading import Lock
from uuid import uuid4

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from fastapi.staticfiles import StaticFiles

from .audio_analysis import AudioAnalysis, AudioReadError, analyze_audio
from .fragment_selection import AudioFragment, make_fragment_preview, select_fragment
from .lyrics import LyricWord, transcribe_lyrics
from .romantic_video import VIDEO_SECONDS, create_video
from .visual_style import select_visual_variants, style_for_prompt


app = FastAPI(title="AI Music Animator API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

_analyses: dict[str, AudioAnalysis] = {}
_jobs: dict[str, dict] = {}
_state_lock = Lock()
_output_dir = Path(
    os.environ.get("AI_MUSIC_ANIMATOR_OUTPUT_DIR", str(Path(__file__).resolve().parents[1] / "output"))
)
_frontend_dir = Path(
    os.environ.get("AI_MUSIC_ANIMATOR_FRONTEND_DIR", str(Path(__file__).resolve().parents[1] / "frontend" / "dist"))
)
_max_upload_bytes = 100 * 1024 * 1024


class GenerateRequest(BaseModel):
    analysis_id: str
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    prompt: str = Field(default="", max_length=500)


def _get_analysis(analysis_id: str) -> AudioAnalysis:
    analysis = _analyses.get(analysis_id)
    if analysis is None:
        raise HTTPException(404, "Сессия анализа не найдена. Загрузите трек и начните заново.")
    return analysis


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/analyze")
async def analyze_track(file: UploadFile = File(...)) -> dict:
    if Path(file.filename or "").suffix.lower() not in {".mp3", ".wav"}:
        raise HTTPException(415, "Поддерживаются только файлы MP3 и WAV.")
    audio_bytes = await file.read(_max_upload_bytes + 1)
    if len(audio_bytes) > _max_upload_bytes:
        raise HTTPException(413, "Размер трека превышает 100 МБ.")
    if not audio_bytes:
        raise HTTPException(400, "Файл пустой.")
    try:
        analysis = analyze_audio(audio_bytes)
        suggestion = select_fragment(analysis, min(VIDEO_SECONDS, analysis.duration_seconds))
    except AudioReadError as error:
        raise HTTPException(422, str(error)) from error

    analysis_id = uuid4().hex
    with _state_lock:
        if len(_analyses) >= 5:
            _analyses.pop(next(iter(_analyses)))
        _analyses[analysis_id] = analysis
    return {
        "analysis_id": analysis_id,
        "duration_seconds": analysis.duration_seconds,
        "tempo_bpm": analysis.tempo_bpm,
        "beat_count": len(analysis.beat_times),
        "suggested_start": suggestion.start_seconds,
        "suggested_end": suggestion.end_seconds,
    }


@app.get("/api/analysis/{analysis_id}/preview")
def preview_fragment(analysis_id: str, start: float = 0, end: float = 12) -> Response:
    analysis = _get_analysis(analysis_id)
    if start < 0 or end <= start or end > analysis.duration_seconds:
        raise HTTPException(422, "Границы фрагмента выходят за пределы трека.")
    if end - start < 3:
        raise HTTPException(422, "Выбери отрывок длиной хотя бы 3 секунды.")
    try:
        preview = make_fragment_preview(analysis, AudioFragment(start, end))
    except AudioReadError as error:
        raise HTTPException(422, str(error)) from error
    return Response(preview, media_type="audio/wav", headers={"Cache-Control": "no-store"})


def _render_job(job_id: str, analysis_id: str, fragment: AudioFragment, prompt: str) -> None:
    analysis = _get_analysis(analysis_id)
    variation = uuid4().hex
    styles = (
        (style_for_prompt(analysis, fragment, prompt, variation=variation),)
        if prompt.strip()
        else select_visual_variants(analysis, fragment, count=6, variation=variation)
    )
    _jobs[job_id].update(status="transcribing", progress=2, current_variant=0)
    lyrics: tuple[LyricWord, ...] = ()
    lyrics_warning = ""
    try:
        lyrics = transcribe_lyrics(analysis, fragment)
    except Exception as error:
        # A transcription/model download failure should not prevent a video render.
        lyrics_warning = f"Слова не распознаны: {error}"
    _jobs[job_id].update(
        status="rendering",
        progress=5,
        lyrics_word_count=len(lyrics),
        lyrics_warning=lyrics_warning,
    )
    videos = []
    try:
        for index, style in enumerate(styles):
            path = _output_dir / f"music-animation-{job_id}-{index + 1}.mp4"
            result = create_video(
                analysis,
                path,
                fragment=fragment,
                visual_style=style,
                lyrics=lyrics,
                on_progress=lambda percent, index=index: _jobs[job_id].update(
                    progress=5 + round((index * 100 + percent) / len(styles) * 0.95),
                    current_variant=index + 1,
                ),
            )
            videos.append(
                {
                    "name": result.style_name,
                    "duration_seconds": result.duration_seconds,
                    "start_seconds": result.start_seconds,
                    "end_seconds": result.end_seconds,
                    "url": f"/api/jobs/{job_id}/videos/{index}",
                }
            )
        _jobs[job_id].update(
            status="complete",
            progress=100,
            videos=videos,
            lyrics_word_count=len(lyrics),
            lyrics_warning=lyrics_warning,
        )
    except Exception as error:  # Keep the error on the job for the polling client.
        _jobs[job_id].update(status="failed", error=str(error), videos=videos)


@app.post("/api/generate", status_code=202)
def generate_video(request: GenerateRequest, background_tasks: BackgroundTasks) -> dict:
    analysis = _get_analysis(request.analysis_id)
    if request.end_seconds > analysis.duration_seconds:
        raise HTTPException(422, "Конец фрагмента выходит за пределы трека.")
    if not 3 <= request.end_seconds - request.start_seconds <= 60:
        raise HTTPException(422, "Длина фрагмента должна быть от 3 до 60 секунд.")
    fragment = AudioFragment(request.start_seconds, request.end_seconds)
    job_id = uuid4().hex
    _jobs[job_id] = {
        "status": "queued",
        "progress": 0,
        "videos": [],
        "lyrics_word_count": 0,
        "lyrics_warning": "",
    }
    background_tasks.add_task(_render_job, job_id, request.analysis_id, fragment, request.prompt)
    return {"job_id": job_id, **_jobs[job_id]}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict:
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Задача генерации не найдена.")
    return {"job_id": job_id, **job}


@app.get("/api/jobs/{job_id}/videos/{index}")
def generated_video(job_id: str, index: int) -> FileResponse:
    job = _jobs.get(job_id)
    if job is None or job.get("status") != "complete" or index not in range(len(job["videos"])):
        raise HTTPException(404, "Готовое видео не найдено.")
    path = _output_dir / f"music-animation-{job_id}-{index + 1}.mp4"
    if not path.is_file():
        raise HTTPException(404, "Файл видео не найден.")
    return FileResponse(path, media_type="video/mp4", filename=f"ai-music-animator-{index + 1}.mp4")


if (_frontend_dir / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=_frontend_dir / "assets"), name="frontend-assets")


@app.get("/", include_in_schema=False)
def frontend_index():
    index = _frontend_dir / "index.html"
    if index.is_file():
        return FileResponse(index)
    return {"name": app.title, "status": "ok", "docs": "/docs"}


@app.get("/{frontend_path:path}", include_in_schema=False)
def frontend_fallback(frontend_path: str):
    index = _frontend_dir / "index.html"
    requested = _frontend_dir / frontend_path
    if requested.is_file():
        return FileResponse(requested)
    if index.is_file():
        return FileResponse(index)
    raise HTTPException(404, "Ресурс не найден.")
