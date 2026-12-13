<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { messages, englishErrors } from './messages.js'

const language = ref(localStorage.getItem('animator-language') === 'en' ? 'en' : 'ru')
const theme = ref(localStorage.getItem('animator-theme') === 'dark' ? 'dark' : 'light')
const t = computed(() => messages[language.value])
watch(language, value => {
  document.documentElement.lang = value
  document.querySelector('meta[name="description"]').content = t.value.intro
  localStorage.setItem('animator-language', value)
}, { immediate: true })
watch(theme, value => {
  document.documentElement.dataset.theme = value
  document.querySelector('meta[name="theme-color"]').content = value === 'dark' ? '#291523' : '#f7f1e4'
  localStorage.setItem('animator-theme', value)
}, { immediate: true })

const dragging = ref(false)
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
const statusKey = ref('')
const renderingOption = ref(1)
const statusText = computed(() => statusKey.value === 'rendering'
  ? `${t.value.rendering} ${renderingOption.value}…`
  : t.value[statusKey.value])
const error = ref('')
const errorMessage = computed(() => t.value[error.value] ||
  (language.value === 'en' ? englishErrors[error.value] : null) || error.value)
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

function selectTrack(file) {
  dragging.value = false
  if (!file || loading.value) return
  clearMedia()
  analysis.value = null
  job.value = null
  error.value = ''
  trackFile.value = file
  trackUrl.value = URL.createObjectURL(file)
  track.value = file
}

async function analyzeTrack() {
  if (!track.value) return
  loading.value = true
  error.value = ''
  statusKey.value = 'listening'
  try {
    const body = new FormData()
    body.append('file', track.value)
    const response = await fetch(api('/api/analyze'), { method: 'POST', body })
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || 'analysisError')
    analysis.value = data
    clipStart.value = Number(data.suggested_start.toFixed(1))
    clipEnd.value = Number(data.suggested_end.toFixed(1))
    job.value = null
  } catch (reason) {
    error.value = reason.message
  } finally {
    loading.value = false
    statusKey.value = ''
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
    if (reason.name !== 'AbortError') error.value = 'previewError'
  }
}

async function createVideo() {
  if (!canGenerate.value) return
  loading.value = true
  progress.value = 0
  error.value = ''
  job.value = null
  statusKey.value = 'scenes'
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
    if (!response.ok) throw new Error(data.detail || 'startError')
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
      if (!response.ok) throw new Error(data.detail || 'pollError')
      progress.value = data.progress || 0
      renderingOption.value = data.current_variant || 1
      statusKey.value = data.status === 'rendering' ? 'rendering' : 'queued'
      if (data.status === 'complete') {
        clearInterval(pollTimer)
        job.value = { ...data, videos: data.videos.map((video) => ({ ...video, url: api(video.url) })) }
        selectedVideo.value = 0
        loading.value = false
        statusKey.value = ''
      } else if (data.status === 'failed') {
        clearInterval(pollTimer)
        throw new Error(data.error || 'renderError')
      }
    } catch (reason) {
      clearInterval(pollTimer)
      loading.value = false
      statusKey.value = ''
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
      <a class="brand" href="#top" :aria-label="t.home">
        <span class="brand-mark">♫</span>
        <span>AI Music Animator</span>
      </a>
      <div class="preferences">
        <label><span>{{ t.theme }}</span><select v-model="theme"><option value="light">{{ t.light }}</option><option value="dark">{{ t.dark }}</option></select></label>
        <label><span>{{ t.language }}</span><select v-model="language"><option value="ru" lang="ru">Русский</option><option value="en" lang="en">English</option></select></label>
      </div>
    </header>

    <section id="top" class="intro">
      <div class="intro-copy">
        <h1>{{ t.title }}<br /><em>{{ t.moment }}</em></h1>
        <p class="intro-text">{{ t.intro }}</p>
      </div>
      <div class="record-art" aria-hidden="true">
        <div class="record-disc"></div>
        <div class="record-sleeve"><div class="sleeve-print"></div></div>
      </div>
    </section>

    <nav class="steps" :aria-label="t.steps">
      <span class="step active"><b>01</b> {{ t.track }}</span><i></i>
      <span class="step" :class="{ active: analysis }"><b>02</b> {{ t.clip }}</span><i></i>
      <span class="step" :class="{ active: job }"><b>03</b> {{ t.animation }}</span>
    </nav>

    <section class="workspace">
      <div class="editor-column">
        <section class="panel upload-panel">
          <div class="section-heading"><span class="section-number">01</span><div><h2>{{ t.music }}</h2><p>{{ t.uploadHint }}</p></div></div>
          <label class="drop-zone" for="track-file" :class="{ 'has-file': trackFile, dragging }"
            @dragover.prevent="dragging = !loading" @dragleave.prevent="dragging = false"
            @drop.prevent="selectTrack($event.dataTransfer.files[0])">
            <input id="track-file" type="file" accept="audio/mpeg,audio/wav,.mp3,.wav" :disabled="loading" @change="selectTrack($event.target.files?.[0])" />
            <span class="upload-icon">↥</span>
            <span class="drop-copy"><strong>{{ trackFile ? trackFile.name : t.drop }}</strong><small>{{ trackFile ? `${(trackFile.size / 1048576).toFixed(1)} ${t.sizeHint}` : t.browse }}</small></span>
            <span class="choose-file">{{ trackFile ? t.replace : t.choose }}</span>
          </label>
          <div v-if="trackUrl" class="full-track"><div class="track-art">♫</div><div class="track-meta"><strong>{{ trackFile?.name }}</strong><span>{{ t.original }}</span></div><audio :src="trackUrl" controls :aria-label="t.listen"></audio></div>
          <button v-if="trackFile && !analysis" class="button primary analyze-button" :disabled="loading" @click="analyzeTrack">{{ loading ? t.analyzing : t.analyze }}<span>↗</span></button>
          <div v-if="analysis" class="analysis-note"><span>✳</span><div><strong>{{ analysis.tempo_bpm ? `${Math.round(analysis.tempo_bpm)} BPM` : t.analyzed }}</strong><small>{{ formatTime(duration) }} · {{ analysis.beat_count }} {{ t.beats }}</small></div><button @click="analyzeTrack">{{ t.reanalyze }}</button></div>
        </section>

        <section v-if="analysis" class="panel clip-panel">
          <div class="section-heading"><span class="section-number">02</span><div><h2>{{ t.findClip }}</h2><p>{{ t.clipHint }}</p></div></div>
          <div class="clip-switch"><button :class="{ selected: !manualSelection }" @click="manualSelection = false; useSuggestion()">{{ t.auto }}</button><button :class="{ selected: manualSelection }" @click="manualSelection = true">{{ t.manual }}</button></div>
          <div class="timeline-card">
            <div class="timeline-top"><span>{{ t.segment }}</span><span class="clip-length">{{ formatTime(clipDuration) }} {{ t.seconds }}</span></div>
            <div class="timeline"><div class="waveform" aria-hidden="true"><i v-for="n in 72" :key="n" :style="{ height: `${18 + ((n * 37 + n * n * 11) % 70)}%` }"></i></div><div class="selection-window" :style="{ left: `${duration ? clipStart / duration * 100 : 0}%`, width: `${duration ? clipDuration / duration * 100 : 0}%` }"><span>{{ t.start }}</span><span>{{ t.end }}</span></div><div class="timeline-times"><span>00:00</span><span>{{ formatTime(duration) }}</span></div></div>
            <div class="range-row"><label for="clip-start">{{ t.start }} <strong>{{ formatTime(clipStart) }}</strong><input id="clip-start" v-model.number="clipStart" type="range" min="0" :max="startLimit" step="0.1" :disabled="!manualSelection" /></label><label for="clip-end">{{ t.end }} <strong>{{ formatTime(clipEnd) }}</strong><input id="clip-end" v-model.number="clipEnd" type="range" :min="clipStart + 3" :max="endLimit" step="0.1" :disabled="!manualSelection" /></label></div>
            <div class="suggestion-row"><span>{{ t.suggested }}</span><button @click="useSuggestion">{{ formatTime(analysis.suggested_start) }} — {{ formatTime(analysis.suggested_end) }} <span>↗</span></button></div>
          </div>
          <div class="preview-card"><div><span class="preview-label">{{ t.listenClip }}</span><span>{{ formatTime(clipStart) }} — {{ formatTime(clipEnd) }}</span></div><audio v-if="previewUrl" :key="previewUrl" :src="previewUrl" controls :aria-label="t.previewClip"></audio><span v-else class="preview-wait">{{ t.preparing }}</span></div>
        </section>

        <section class="panel style-panel">
          <div class="section-heading"><span class="section-number" aria-hidden="true">✦</span><div><h2>{{ t.story }}</h2><p>{{ t.directions }}</p></div></div>
          <div class="mode-cards">
            <button class="mode-card" :class="{ selected: mode === 'variants' }" @click="mode = 'variants'"><span class="mode-icon mode-rings">◉</span><strong>{{ t.surprise }}</strong><small>{{ t.six }}</small><span class="check">✓</span></button>
            <button class="mode-card" :class="{ selected: mode === 'prompt' }" @click="mode = 'prompt'"><span class="mode-icon mode-spark">✳</span><strong>{{ t.myPrompt }} <span class="coming-soon">{{ t.soon }}</span></strong><small>{{ t.describe }}</small><span class="check">✓</span></button>
          </div>
          <label v-if="mode === 'prompt'" class="prompt-field"><span>{{ t.idea }}</span><textarea v-model="prompt" maxlength="500" :placeholder="t.example"></textarea><small>{{ t.promptHint }}</small></label>
          <button v-if="analysis" class="button primary generate-button" :disabled="!canGenerate" @click="createVideo">{{ loading ? t.creating : mode === 'prompt' ? t.generateMine : t.generateSix }}<span>↗</span></button>
          <div v-if="analysis && loading" class="progress-wrap"><div class="progress-caption"><span>{{ statusText }}</span><strong>{{ progress }}%</strong></div><div class="progress-track"><i :style="{ width: `${progress}%` }"></i></div></div>
        </section>

        <p v-if="error" class="error-message" role="alert">{{ errorMessage }}</p>
      </div>

      <aside class="preview-column">
        <div class="preview-sticky">
          <div class="preview-heading"><span>{{ t.draft }}</span><span class="aspect-tag">9:16</span></div>
          <div class="phone-frame">
            <video v-if="job?.videos?.length" :key="job.videos[selectedVideo].url" :src="job.videos[selectedVideo].url" controls playsinline :aria-label="t.previewVideo"></video>
            <div v-else class="poster">
              <div class="poster-sun" aria-hidden="true"></div>
              <div class="poster-ridge distant" aria-hidden="true"></div>
              <div class="poster-ridge near" aria-hidden="true"></div>
              <div class="poster-caption">
                <strong>{{ trackFile?.name || t.yourTrack }}</strong>
                <span>{{ analysis ? t.animationHere : t.uploadFirst }}</span>
              </div>
            </div>
          </div>
          <div v-if="job?.videos?.length" class="result-list"><button v-for="(video, index) in job.videos" :key="video.url" :aria-pressed="selectedVideo === index" :class="{ active: selectedVideo === index }" @click="selectedVideo = index"><span><strong>{{ video.name || `${t.option} ${index + 1}` }}</strong><small>{{ formatTime(video.duration_seconds) }} · {{ t.vertical }}</small></span><span class="result-arrow">↗</span></button><a class="download-button" :href="job.videos[selectedVideo].url" :download="`ai-music-animator-${selectedVideo + 1}.mp4`">↓ &nbsp; {{ t.download }}</a></div>
          <p v-else class="preview-footnote">{{ t.footnote }}</p>
          <div class="privacy-note"><span>✳</span> {{ t.privacy }}</div>
        </div>
      </aside>
    </section>

  </main>
</template>
