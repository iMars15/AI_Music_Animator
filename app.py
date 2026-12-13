from pathlib import Path
from uuid import uuid4

import streamlit as st

from audio_analysis import AudioReadError, analyze_audio
from fragment_selection import make_fragment_preview, select_fragment
from romantic_video import VIDEO_SECONDS, create_video


def clear_analysis() -> None:
    st.session_state.pop("audio_analysis", None)
    st.session_state.pop("audio_fragment", None)
    st.session_state.pop("video_result", None)


def clear_video() -> None:
    st.session_state.pop("video_result", None)


st.set_page_config(page_title="AI Music Animator", layout="centered")

st.html(
    """
    <style>
        [data-testid="stAppViewContainer"] {
            background: radial-gradient(ellipse at 70% 0%, #272444 0%, #101018 52%);
        }
        [data-testid="stHeader"] { background: transparent; }
        .hero {
            border: 1px solid #625383;
            border-radius: 24px;
            background: linear-gradient(135deg, #1a1928, #30234a);
            padding: clamp(24px, 6vw, 48px);
        }
        .hero h1 {
            font-size: clamp(2.3rem, 6vw, 3.75rem);
            line-height: 1.05;
            letter-spacing: -0.055em;
            margin: 0 0 0.75rem;
            padding: 0;
        }
        .hero p { color: #ddd4ed; margin: 0; }
        .step-label {
            margin: 22px 0 8px;
            color: #bea8d1;
            font-size: .75rem;
            font-weight: 650;
            letter-spacing: .12em;
            text-transform: uppercase;
        }
        [data-testid="stAudio"] { margin-bottom: .6rem; }
        div.stButton > button[kind="primary"] {
            min-height: 3.25rem;
            border: 1px solid #ba9de7;
            border-radius: 16px;
            background: linear-gradient(110deg, #ac76c3, #8b73dc);
            font-weight: 750;
            letter-spacing: .035em;
            box-shadow: 0 8px 25px rgba(149, 105, 208, .23);
        }
    </style>
    <section class="hero">
        <h1>AI Music Animator</h1>
        <p>Превратите песню в короткий вертикальный фильм. Сюжет и визуальная подача меняются от ролика к ролику.</p>
    </section>
    """
)

st.html('<p class="step-label">01 &nbsp; Ваша песня</p>')
track = st.file_uploader(
    "Выберите песню", type=["mp3", "wav"], on_change=clear_analysis
)
track_data = track.getvalue() if track is not None else b""

if track is not None:
    if track_data:
        is_mp3 = Path(track.name).suffix.lower() == ".mp3"
        audio_format = "audio/mpeg" if is_mp3 else "audio/wav"
        st.audio(track_data, format=audio_format)
        st.caption(f"{track.name} · {len(track_data) / 1_048_576:.1f} МБ")
    else:
        st.error("Файл пустой. Загрузите другой трек.")

st.html('<p class="step-label">02 &nbsp; Автоматическая история</p>')
if st.button("✦  СОЗДАТЬ МОЙ РОЛИК", type="primary", width="stretch", disabled=not track_data):
    clear_analysis()
    clear_video()
    with st.spinner("Слушаю музыку, ищу выразительный момент и признаки вокала…"):
        try:
            analysis = analyze_audio(track_data)
            fragment = select_fragment(analysis, VIDEO_SECONDS)
            preview = make_fragment_preview(analysis, fragment)
            st.session_state["audio_analysis"] = analysis
            st.session_state["audio_fragment"] = (fragment, preview)
        except AudioReadError as error:
            st.error(str(error))
    analysis = st.session_state.get("audio_analysis")
    if analysis is not None:
        generation_progress = st.progress(0, text="Пишу сцены для твоей песни…")
        with st.spinner("Собираю сцены и синхронизирую их с музыкой…"):
            try:
                result = create_video(
                    analysis,
                    Path(__file__).parent / "output" / f"love-story-{uuid4().hex}.mp4",
                    fragment=fragment,
                    on_progress=lambda percent: generation_progress.progress(
                        percent, text="Рисую анимированные сцены…"
                    ),
                )
                generation_progress.progress(100, text="Ролик готов!")
                st.session_state["video_result"] = result
            except RuntimeError as error:
                generation_progress.empty()
                st.error(str(error))
            except OSError as error:
                generation_progress.empty()
                st.error(f"Не удалось сохранить ролик: {error}")

fragment_result = st.session_state.get("audio_fragment")
if fragment_result is not None:
    fragment, preview = fragment_result
    st.subheader("Выбранный фрагмент")
    st.caption(f"С {fragment.start_seconds:.2f} по {fragment.end_seconds:.2f} с от начала трека")
    st.audio(preview, format="audio/wav")
    st.caption(
        "При выборе учитываются ритм, энергия и примерные признаки вокала. Это пока "
        "оценка по звучанию, а не распознавание текста: солирующий инструмент может быть принят за голос."
    )

video_result = st.session_state.get("video_result")
if video_result is not None:
    st.success("Твоя история готова к просмотру и публикации.")
    st.caption(f"Стиль · {video_result.style_name}")
    st.video(video_result.path.read_bytes())
    st.caption(
        f"Вертикальный MP4 · 9:16 · 1080 × 1920 · {video_result.duration_seconds:.1f} с · "
        f"момент трека {video_result.start_seconds:.1f}–{video_result.end_seconds:.1f} с"
    )
    st.download_button(
        "⇩  СКАЧАТЬ ВИДЕО MP4",
        data=video_result.path.read_bytes(),
        file_name="ai-music-animator-love-story.mp4",
        mime="video/mp4",
        type="primary",
        width="stretch",
    )

analysis = st.session_state.get("audio_analysis")
if analysis is not None:
    if analysis.tempo_bpm is not None:
        st.caption(
            f"✦ Ритм определён: {analysis.tempo_bpm:.0f} BPM · "
            f"{len(analysis.beat_times)} акцентов синхронизируют анимацию сердца и сцены"
        )
    if analysis.duration_seconds < 3:
        st.info("Загрузи песню длиной хотя бы в 3 секунды для создания ролика.")
