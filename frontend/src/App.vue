<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'

const track = ref(null)
const trackUrl = ref('')
const trackFile = ref(null)
const analysis = ref(null)
const manualSelection = ref(true)
const clipStart = ref(0)
const clipEnd = ref(12)
const previewUrl = ref('')
const mode = ref('variants')
const prompt = ref('')
const loading = ref(false)
const progress = ref(0)
const statusText = ref('')
const error = ref('')
const job = ref(null)
const selectedVideo = ref(0)
let pollTimer
let previewTimer
let previewController

const duration = computed(() => analysis.value?.duration_seconds ?? 0)
const startLimit = computed(() => Math.max(0, duration.value - 3))
const endLimit = computed(() => Math.min(duration.value, clipStart.value + 60))
const clipDuration = computed(() => Math.max(0, clipEnd.value - clipStart.value))
const canGenerate = computed(() => Boolean(analysis.value) && clipDuration.value >= 3 && !loading.value && (mode.value !== 'prompt' || prompt.value.trim()))
const api = (path) => `${import.meta.env.VITE_API_URL || ''}${path}`

function formatTime(seconds) {
  const safe = Math.max(0, Math.floor(seconds || 0))
  return `${String(Math.floor(safe / 60)).padStart(2, '0')}:${String(safe % 60).padStart(2, '0')}`
}

function clearMedia() {
  if (trackUrl.value) URL.revokeObjectURL(trackUrl.value)
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  trackUrl.value = ''
  previewUrl.value = ''
}

function onFile(event) {
  clearMedia()
  const file = event.target.files?.[0]
  analysis.value = null
  job.value = null
  error.value = ''
  if (!file) return
  trackFile.value = file
  trackUrl.value = URL.createObjectURL(file)
  track.value = file
}

async function analyzeTrack() {
  if (!track.value) return
  loading.value = true
  error.value = ''
  statusText.value = 'Слушаю ритм и ищу выразительный момент…'
  try {
    const body = new FormData()
    body.append('file', track.value)
    const response = await fetch(api('/api/analyze'), { method: 'POST', body })
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || 'Не удалось проанализировать трек')
    analysis.value = data
    clipStart.value = Number(data.suggested_start.toFixed(1))
    clipEnd.value = Number(data.suggested_end.toFixed(1))
    job.value = null
  } catch (reason) {
    error.value = reason.message
  } finally {
    loading.value = false
    statusText.value = ''
  }
}

function useSuggestion() {
  if (!analysis.value) return
  clipStart.value = Number(analysis.value.suggested_start.toFixed(1))
  clipEnd.value = Number(analysis.value.suggested_end.toFixed(1))
}

watch([clipStart, clipEnd, analysis], () => {
  if (!analysis.value || !Number.isFinite(clipStart.value) || !Number.isFinite(clipEnd.value) || clipDuration.value < 3) return
  clearTimeout(previewTimer)
  previewTimer = setTimeout(loadPreview, 180)
})

async function loadPreview() {
  previewController?.abort()
  previewController = new AbortController()
  const params = new URLSearchParams({ start: clipStart.value.toFixed(2), end: clipEnd.value.toFixed(2) })
  try {
    const response = await fetch(api(`/api/analysis/${analysis.value.analysis_id}/preview?${params}`), { signal: previewController.signal })
    if (!response.ok) return
    const blob = await response.blob()
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = URL.createObjectURL(blob)
  } catch (reason) {
    if (reason.name !== 'AbortError') error.value = 'Не удалось загрузить отрывок для прослушивания.'
  }
}

async function createVideo() {
  if (!canGenerate.value) return
  loading.value = true
  progress.value = 0
  error.value = ''
  job.value = null
  statusText.value = 'Готовлю сцены и синхронизирую их с музыкой…'
  try {
    const response = await fetch(api('/api/generate'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        analysis_id: analysis.value.analysis_id,
        start_seconds: clipStart.value,
        end_seconds: clipEnd.value,
        prompt: mode.value === 'prompt' ? prompt.value.trim() : '',
      }),
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || 'Не удалось начать создание видео')
    pollJob(data.job_id)
  } catch (reason) {
    loading.value = false
    error.value = reason.message
  }
}

function pollJob(id) {
  clearInterval(pollTimer)
  pollTimer = setInterval(async () => {
    try {
      const response = await fetch(api(`/api/jobs/${id}`))
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Не удалось проверить задачу')
      progress.value = data.progress || 0
      statusText.value = data.status === 'rendering' ? `Создаю вариант ${data.current_variant || 1}…` : 'Задача в очереди…'
      if (data.status === 'complete') {
        clearInterval(pollTimer)
        job.value = { ...data, videos: data.videos.map((video) => ({ ...video, url: api(video.url) })) }
        selectedVideo.value = 0
        loading.value = false
        statusText.value = ''
      } else if (data.status === 'failed') {
        clearInterval(pollTimer)
        throw new Error(data.error || 'Не удалось создать видео')
      }
    } catch (reason) {
      clearInterval(pollTimer)
      loading.value = false
      statusText.value = ''
      error.value = reason.message
    }
  }, 900)
}

onBeforeUnmount(() => {
  clearInterval(pollTimer)
  clearTimeout(previewTimer)
  previewController?.abort()
  clearMedia()
})
</script>

<template>
  <main class="shell">
    <header class="topbar">
      <a class="brand" href="#top" aria-label="AI Music Animator — начало">
        <span class="brand-mark">♫</span>
        <span>muse<span class="brand-dot">.</span>motion</span>
      </a>
      <div class="top-note"><span class="live-dot"></span> твоя музыка, твой визуальный мир</div>
      <span class="top-index">STUDIO&nbsp; / &nbsp;01</span>
    </header>

    <section id="top" class="intro">
      <div class="intro-copy">
        <p class="eyebrow"><span>✳</span> AI MUSIC ANIMATOR</p>
        <h1>Поймай свой<br /><em>момент.</em></h1>
        <p class="intro-text">Преврати любимый трек в короткую анимацию с собственным настроением и стилем.</p>
      </div>
      <div class="cover-art" aria-hidden="true">
        <div class="cover-orbit orbit-one"></div><div class="cover-orbit orbit-two"></div>
        <div class="cover-sun"></div><div class="cover-note">♫</div>
        <span class="cover-caption">SOUND<br />IN COLOR</span>
        <span class="cover-number">01—04</span>
      </div>
    </section>

    <nav class="steps" aria-label="Этапы создания видео">
      <span class="step active"><b>01</b> Трек</span><i></i>
      <span class="step" :class="{ active: analysis }"><b>02</b> Отрывок</span><i></i>
      <span class="step" :class="{ active: job }"><b>03</b> Анимация</span>
    </nav>

    <section class="workspace">
      <div class="editor-column">
        <section class="panel upload-panel">
          <div class="section-heading"><span class="section-number">01</span><div><h2>Сначала — музыка</h2><p>Загрузи MP3 или WAV, остальное мы подхватим.</p></div></div>
          <label class="drop-zone" for="track-file" :class="{ 'has-file': trackFile }">
            <input id="track-file" type="file" accept="audio/mpeg,audio/wav,.mp3,.wav" @change="onFile" />
            <span class="upload-icon">↥</span>
            <span class="drop-copy"><strong>{{ trackFile ? trackFile.name : 'Перетащи трек сюда' }}</strong><small>{{ trackFile ? `${(trackFile.size / 1048576).toFixed(1)} МБ · можно выбрать другой файл` : 'или выбери файл на устройстве · MP3 / WAV' }}</small></span>
            <span class="choose-file">{{ trackFile ? 'ЗАМЕНИТЬ' : 'ВЫБРАТЬ ФАЙЛ' }}</span>
          </label>
          <div v-if="trackUrl" class="full-track"><div class="track-art">♫</div><div class="track-meta"><strong>{{ trackFile?.name }}</strong><span>ОРИГИНАЛЬНЫЙ ТРЕК</span></div><audio :src="trackUrl" controls aria-label="Прослушать полный трек"></audio></div>
          <button v-if="trackFile && !analysis" class="button primary analyze-button" :disabled="loading" @click="analyzeTrack">{{ loading ? 'АНАЛИЗИРУЮ…' : '✦  НАЙТИ МОМЕНТ В ТРЕКЕ' }}<span>↗</span></button>
          <div v-if="analysis" class="analysis-note"><span>✳</span><div><strong>{{ analysis.tempo_bpm ? `${Math.round(analysis.tempo_bpm)} BPM` : 'Трек проанализирован' }}</strong><small>{{ formatTime(duration) }} · {{ analysis.beat_count }} ритмических акцентов</small></div><button @click="analyzeTrack">ПЕРЕАНАЛИЗИРОВАТЬ</button></div>
        </section>

        <section v-if="analysis" class="panel clip-panel">
          <div class="section-heading"><span class="section-number">02</span><div><h2>Найди свой отрывок</h2><p>ИИ предложил яркий момент — можно выбрать свой.</p></div></div>
          <div class="clip-switch"><button :class="{ selected: !manualSelection }" @click="manualSelection = false; useSuggestion()">✦ Подобрать за меня</button><button :class="{ selected: manualSelection }" @click="manualSelection = true">Выбрать вручную</button></div>
          <div class="timeline-card">
            <div class="timeline-top"><span>ФРАГМЕНТ ТРЕКА</span><span class="clip-length">{{ formatTime(clipDuration) }} СЕК</span></div>
            <div class="timeline"><div class="waveform" aria-hidden="true"><i v-for="n in 72" :key="n" :style="{ height: `${18 + ((n * 37 + n * n * 11) % 70)}%` }"></i></div><div class="selection-window" :style="{ left: `${duration ? clipStart / duration * 100 : 0}%`, width: `${duration ? clipDuration / duration * 100 : 0}%` }"><span>IN</span><span>OUT</span></div><div class="timeline-times"><span>00:00</span><span>{{ formatTime(duration) }}</span></div></div>
            <div class="range-row"><label for="clip-start">НАЧАЛО <strong>{{ formatTime(clipStart) }}</strong><input id="clip-start" v-model.number="clipStart" type="range" min="0" :max="startLimit" step="0.1" :disabled="!manualSelection" /></label><label for="clip-end">КОНЕЦ <strong>{{ formatTime(clipEnd) }}</strong><input id="clip-end" v-model.number="clipEnd" type="range" :min="clipStart + 3" :max="endLimit" step="0.1" :disabled="!manualSelection" /></label></div>
            <div class="suggestion-row"><span>ПРЕДЛОЖЕННЫЙ ОТРЫВОК</span><button @click="useSuggestion">{{ formatTime(analysis.suggested_start) }} — {{ formatTime(analysis.suggested_end) }} <span>↗</span></button></div>
          </div>
          <div class="preview-card"><div><span class="preview-label">СЛУШАЕМ ВЫБРАННОЕ</span><span>{{ formatTime(clipStart) }} — {{ formatTime(clipEnd) }}</span></div><audio v-if="previewUrl" :key="previewUrl" :src="previewUrl" controls aria-label="Предпрослушать выбранный фрагмент"></audio><span v-else class="preview-wait">Подготавливаю отрывок…</span></div>
        </section>

        <section v-if="analysis" class="panel style-panel">
          <div class="section-heading"><span class="section-number">03</span><div><h2>Какой будет история?</h2><p>Три разных направления — или твоя собственная идея.</p></div></div>
          <div class="mode-cards">
            <button class="mode-card" :class="{ selected: mode === 'variants' }" @click="mode = 'variants'"><span class="mode-icon mode-rings">◉</span><strong>Удиви меня</strong><small>3 варианта анимации</small><span class="check">✓</span></button>
            <button class="mode-card" :class="{ selected: mode === 'prompt' }" @click="mode = 'prompt'"><span class="mode-icon mode-spark">✳</span><strong>Мой промт</strong><small>Опиши атмосферу словами</small><span class="check">✓</span></button>
          </div>
          <label v-if="mode === 'prompt'" class="prompt-field"><span>ТВОЯ ИДЕЯ</span><textarea v-model="prompt" maxlength="500" placeholder="Например: тёплый вечерний город, розовые огни и медленное движение камеры"></textarea><small>Подсказки пока настраивают доступные процедурные стили.</small></label>
          <button class="button primary generate-button" :disabled="!canGenerate" @click="createVideo">{{ loading ? 'СОЗДАЮ ТВОИ СЦЕНЫ…' : mode === 'prompt' ? '✦  СОЗДАТЬ МОЮ АНИМАЦИЮ' : '✦  СОЗДАТЬ 3 УНИКАЛЬНЫХ ВАРИАНТА' }}<span>↗</span></button>
          <div v-if="loading" class="progress-wrap"><div class="progress-caption"><span>{{ statusText }}</span><strong>{{ progress }}%</strong></div><div class="progress-track"><i :style="{ width: `${progress}%` }"></i></div></div>
        </section>

        <p v-if="error" class="error-message" role="alert">{{ error }}</p>
      </div>

      <aside class="preview-column">
        <div class="preview-sticky">
          <div class="preview-heading"><span>МОЙ ВИЗУАЛЬНЫЙ ЧЕРНОВИК</span><span class="aspect-tag">9:16</span></div>
          <div class="phone-frame">
            <video v-if="job?.videos?.length" :key="job.videos[selectedVideo].url" :src="job.videos[selectedVideo].url" controls playsinline aria-label="Предпросмотр созданной вертикальной анимации"></video>
            <div v-else class="phone-placeholder"><div class="placeholder-glow"></div><div class="placeholder-orbit"></div><div class="placeholder-heart">♡</div><span class="placeholder-song">{{ trackFile?.name || 'ТВОЙ ТРЕК' }}</span><div class="placeholder-wave"><i v-for="n in 19" :key="n" :style="{ height: `${12 + ((n * 19 + n * n * 7) % 55)}%` }"></i></div><span class="placeholder-hint">{{ analysis ? 'ТВОЯ АНИМАЦИЯ ПОЯВИТСЯ ЗДЕСЬ' : 'ЗАГРУЗИ МУЗЫКУ, ЧТОБЫ НАЧАТЬ' }}</span><div class="phone-time">{{ formatTime(clipStart) }} — {{ formatTime(clipEnd) }}</div></div>
            <div class="phone-top"><span>muse.motion</span><span>•••</span></div><div class="phone-bottom"><span>{{ trackFile ? '♫  ' + trackFile.name.slice(0, 25) : '♫  YOUR SOUND, YOUR STORY' }}</span><i>♡</i></div>
          </div>
          <div v-if="job?.videos?.length" class="result-list"><button v-for="(video, index) in job.videos" :key="video.url" :class="{ active: selectedVideo === index }" @click="selectedVideo = index"><span class="result-dot">0{{ index + 1 }}</span><span><strong>{{ video.name }}</strong><small>{{ formatTime(video.duration_seconds) }} · вертикальное видео</small></span><span class="result-arrow">↗</span></button><a class="download-button" :href="job.videos[selectedVideo].url" :download="`muse-motion-${selectedVideo + 1}.mp4`">↓ &nbsp; СКАЧАТЬ MP4</a></div>
          <p v-else class="preview-footnote">Твой ролик будет вертикальным, ритмичным и готовым для TikTok.</p>
          <div class="privacy-note"><span>✳</span> Музыка остаётся в приложении и не уходит в AI-сервисы.</div>
        </div>
      </aside>
    </section>
    <footer><span>MUSE.MOTION — CREATE WHAT YOU FEEL</span><span>MADE FROM SOUND ✳</span></footer>
  </main>
</template>
