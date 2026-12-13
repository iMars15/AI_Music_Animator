from pathlib import Path
from uuid import uuid4

import streamlit as st

from backend.audio_analysis import AudioReadError, analyze_audio
from backend.fragment_selection import AudioFragment, make_fragment_preview, select_fragment
from backend.romantic_video import VIDEO_SECONDS, create_video
from backend.visual_style import select_visual_variants


def clear_analysis() -> None:
    st.session_state.pop("audio_analysis", None)
    st.session_state.pop("suggested_fragment", None)
    st.session_state.pop("manual_fragment_range", None)
    st.session_state.pop("audio_fragment", None)
    st.session_state.pop("video_variants", None)


def clear_video() -> None:
    st.session_state.pop("video_variants", None)


st.set_page_config(page_title="AI Music Animator", layout="centered")

st.html(
    """
    <style>
        [data-testid="stAppViewContainer"] { background: radial-gradient(ellipse at 85% 4%, #ffe6f4 0%, #f5eafa 43%, #eeeaff 100%); color: #30243d; }
        [data-testid="stHeader"] { background: transparent; }
        [data-testid="stMainBlockContainer"] { max-width: 760px; padding-top: 2rem; }
        .hero {
            border: 1px solid rgba(255,255,255,.9);
            border-radius: 30px;
            background: linear-gradient(135deg, rgba(255,255,255,.96), rgba(255,241,249,.93));
            padding: clamp(24px, 6vw, 48px);
            box-shadow: 0 18px 55px rgba(109,79,132,.12);
        }
        .hero h1 {
            font-size: clamp(2.3rem, 6vw, 3.75rem);
            line-height: 1.05;
            letter-spacing: -0.055em;
            margin: 0 0 0.75rem;
            padding: 0;
        }
        .hero p { color: #786881; margin: 0; }
        .step-label {
            margin: 22px 0 8px;
            color: #947ca7;
            font-size: .75rem;
            font-weight: 650;
            letter-spacing: .12em;
            text-transform: uppercase;
        }
        [data-testid="stAudio"] { margin-bottom: .6rem; }
        div.stButton > button[kind="primary"] {
            min-height: 3.25rem;
            border: 1px solid #e1b4db;
            border-radius: 17px;
            color: white;
            background: linear-gradient(110deg, #d66eaa, #9273df);
            font-weight: 750;
            letter-spacing: .035em;
            box-shadow: 0 8px 25px rgba(170, 104, 184, .24);
        }
    </style>
    <section class="hero">
        <h1>AI Music Animator</h1>
        <p>Выбери момент из песни, послушай его и создай свой вертикальный музыкальный ролик.</p>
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

st.html('<p class="step-label">02 &nbsp; Фрагмент песни</p>')
fragment_mode = st.radio(
    "Выбор фрагмента", ("Автоматически", "Выбрать вручную"), horizontal=True, key="fragment_mode"
)

st.html('<p class="step-label">03 &nbsp; Как придумать анимацию</p>')
generation_mode = st.radio(
    "Способ генерации",
    ("Несколько вариантов", "Мой промт"),
    horizontal=True,
    label_visibility="collapsed",
    key="generation_mode",
)
visual_prompt = ""
if generation_mode == "Мой промт":
    visual_prompt = st.text_area(
        "Опиши, как должен выглядеть ролик",
        placeholder="Например: ночной город под дождём, холодные синие огни, медленное кинематографичное движение",
        max_chars=500,
        key="visual_prompt",
    )
    st.caption(
        "Промт влияет на палитру и художественную подачу. Сейчас подсказки обрабатываются локально; "
        "генеративный AI-сервис для создания сцен ещё не подключён."
    )

if st.button("◉  АНАЛИЗИРОВАТЬ ТРЕК", width="stretch", disabled=not track_data):
    clear_video()
    with st.spinner("Слушаю музыку и выбираю выразительный фрагмент…"):
        try:
            analysis = analyze_audio(track_data)
            fragment = select_fragment(analysis, VIDEO_SECONDS)
            st.session_state["audio_analysis"] = analysis
            st.session_state["suggested_fragment"] = fragment
            st.session_state["manual_fragment_range"] = (fragment.start_seconds, fragment.end_seconds)
            st.rerun()
        except AudioReadError as error:
            st.error(str(error))

analysis = st.session_state.get("audio_analysis")
if analysis is not None:
    suggested = st.session_state["suggested_fragment"]
    if analysis.duration_seconds >= 3:
        if fragment_mode == "Выбрать вручную":
            latest_start = max(0.0, analysis.duration_seconds - 3.0)
            st.caption(f"Автоподбор предложил {suggested.start_seconds:.1f}–{suggested.end_seconds:.1f} с. Длину можно менять на шкале.")
            selected_range = st.slider(
                "Границы отрывка · длина 3–12 секунд",
                min_value=0.0,
                max_value=float(latest_start),
                value=(float(min(suggested.start_seconds, latest_start)), float(min(suggested.end_seconds, analysis.duration_seconds))),
                step=0.1,
                key="manual_fragment_range",
            )
            fragment = AudioFragment(float(selected_range[0]), float(selected_range[1]))
        else:
            fragment = suggested
        preview = make_fragment_preview(analysis, fragment)
        st.subheader("Предпрослушивание фрагмента")
        st.caption(f"{fragment.start_seconds:.1f}–{fragment.end_seconds:.1f} с от начала песни")
        st.audio(preview, format="audio/wav")
        st.caption("Автоподбор оценивает ритм, энергию и примерные признаки вокала; солирующий инструмент может быть принят за голос.")
        create_label = "✦  СОЗДАТЬ РОЛИК ПО ПРОМТУ" if generation_mode == "Мой промт" else "✦  СОЗДАТЬ 3 ВАРИАНТА"
        if st.button(create_label, type="primary", width="stretch", disabled=(generation_mode == "Мой промт" and not visual_prompt.strip())):
            visual_variants = select_visual_variants(analysis, fragment) if generation_mode == "Несколько вариантов" else (None,)
            generation_progress = st.progress(0, text="Подготавливаю анимацию…")
            completed = []
            project_root = Path(__file__).resolve().parents[1]
            with st.spinner("Создаю анимации и синхронизирую их с музыкой…"):
                try:
                    for index, style in enumerate(visual_variants):
                        result = create_video(
                            analysis, project_root / "output" / f"music-animation-{uuid4().hex}.mp4",
                            fragment=fragment, visual_style=style,
                            prompt=visual_prompt if generation_mode == "Мой промт" else "",
                            on_progress=lambda percent, index=index: generation_progress.progress(
                                min(99, round((index + percent / 100) / len(visual_variants) * 100)),
                                text=f"Рендерю вариант {index + 1} из {len(visual_variants)}…",
                            ),
                        )
                        completed.append(result)
                    generation_progress.progress(100, text="Ролик готов!")
                    st.session_state["video_variants"] = completed
                    st.session_state["audio_fragment"] = (fragment, preview)
                    st.rerun()
                except RuntimeError as error:
                    generation_progress.empty()
                    st.error(str(error))
                except OSError as error:
                    generation_progress.empty()
                    st.error(f"Не удалось сохранить ролик: {error}")
    else:
        st.info("Трек должен длиться хотя бы 3 секунды для создания ролика.")

fragment_result = st.session_state.get("audio_fragment")
if fragment_result is not None:
    fragment, _preview = fragment_result
    st.caption(f"Для готового ролика использован фрагмент {fragment.start_seconds:.1f}–{fragment.end_seconds:.1f} с.")

video_variants = st.session_state.get("video_variants")
if video_variants:
    st.success("Готово! Выбери ролик, который тебе больше нравится.")
    columns = st.columns(len(video_variants))
    for index, (column, result) in enumerate(zip(columns, video_variants)):
        with column:
            st.caption(f"Сгенерированный вариант {index + 1}")
            st.video(result.path.read_bytes())
            st.caption(result.style_name)

    selected_index = 0
    if len(video_variants) > 1:
        selected_label = st.radio(
            "Какой вариант скачать?",
            [f"Вариант {index + 1}" for index in range(len(video_variants))],
            horizontal=True,
            key="selected_generated_video",
        )
        selected_index = int(selected_label.split()[-1]) - 1
    video_result = video_variants[selected_index]
    st.caption(
        f"Выбранный ролик · MP4 9:16 · 1080 × 1920 · {video_result.duration_seconds:.1f} с · "
        f"фрагмент {video_result.start_seconds:.1f}–{video_result.end_seconds:.1f} с"
    )
    st.download_button(
        "⇩  СКАЧАТЬ ВЫБРАННЫЙ MP4",
        data=video_result.path.read_bytes(),
        file_name=f"ai-music-animator-variant-{selected_index + 1}.mp4",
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
