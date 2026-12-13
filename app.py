from pathlib import Path

import streamlit as st

from audio_analysis import AudioReadError, analyze_audio


def clear_analysis() -> None:
    st.session_state.pop("audio_analysis", None)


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
    </style>
    <section class="hero">
        <h1>AI Music Animator</h1>
        <p>Загрузите трек в MP3 или WAV.</p>
    </section>
    """
)

track = st.file_uploader(
    "Музыкальный файл", type=["mp3", "wav"], on_change=clear_analysis
)
track_data = track.getvalue() if track is not None else b""

if track is not None:
    if track_data:
        is_mp3 = Path(track.name).suffix.lower() == ".mp3"
        audio_format = "audio/mpeg" if is_mp3 else "audio/wav"
        st.audio(track_data, format=audio_format)
    else:
        st.error("Файл пустой. Загрузите другой трек.")

if st.button("GENERATE", type="primary", width="stretch", disabled=not track_data):
    clear_analysis()
    with st.spinner("Анализируем трек…"):
        try:
            st.session_state["audio_analysis"] = analyze_audio(track_data)
        except AudioReadError as error:
            st.error(str(error))

analysis = st.session_state.get("audio_analysis")
if analysis is not None:
    st.subheader("Анализ трека")
    duration_column, tempo_column, beats_column = st.columns(3)
    duration_column.metric("Длительность", f"{analysis.duration_seconds:.2f} с")
    tempo_label = f"{analysis.tempo_bpm:.1f} BPM" if analysis.tempo_bpm is not None else "—"
    tempo_column.metric("Темп", tempo_label)
    beats_column.metric("Найдено ударов", len(analysis.beat_times))

    if analysis.beat_times:
        with st.expander("Позиции ударов"):
            st.dataframe(
                {
                    "Удар": range(1, len(analysis.beat_times) + 1),
                    "Время, с": [round(time, 3) for time in analysis.beat_times],
                },
                hide_index=True,
            )
    else:
        st.info("Выраженный ритм не определён.")
