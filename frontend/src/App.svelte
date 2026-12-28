<script lang="ts">
  type Project = {
    id: string
    name: string
    description: string
    settings: Record<string, any>
  }

  type Stage = {
    id: string
    label: string
    description: string
  }

  const stages: Stage[] = [
    { id: 'source', label: 'Source', description: 'Choose or reroll a Reddit post' },
    { id: 'narration', label: 'Narration', description: 'Edit the script and versions' },
    { id: 'voice', label: 'Voice', description: 'Generate or choose a voice track' },
    { id: 'transcript_check', label: 'Transcript Check', description: 'Compare Whisper with narration' },
    { id: 'background', label: 'Background', description: 'Choose or reroll footage' },
    { id: 'subtitles', label: 'Subtitles', description: 'Transcribe, edit, and style words' },
    { id: 'reddit_card', label: 'Reddit Card', description: 'Optional post intro image (beta)' },
    { id: 'render', label: 'Render', description: 'Preview and export the final video' },
  ]

  let projects = $state<Project[]>([])
  let activeProject = $state<Project | null>(null)
  let activeStage = $state('source')
  let backendStatus = $state('checking')
  let error = $state('')
  let newProjectName = $state('')
  let customSourceText = $state('')
  let setupOpen = $state(true)
  let setupLoading = $state(true)
  let setupInfo = $state<{
    config_path: string
    config_exists: boolean
    config: Record<string, Record<string, string>>
    dependencies: Record<string, unknown>
  } | null>(null)
  let setupSaving = $state(false)
  let setupInstalling = $state(false)
  let sourceUrl = $state('')
  let sourceSubreddit = $state('')
  let sourceNotice = $state('')
  let sourceLoading = $state(false)
  let sourceTitle = $state('')
  let sourceBody = $state('')
  let narrationText = $state('')
  let sourceMode = $state<'body' | 'comments'>('body')
  let commentCount = $state(5)
  let loadedSourceUrl = $state('')
  let loadedSubreddit = $state('')
  let loadedScore = $state(0)
  let loadedCommentCount = $state(0)
  let cardSubreddit = $state(true)
  let cardTitle = $state(true)
  let cardScore = $state(true)
  let cardComments = $state(true)
  let highestUnlocked = $state(1)
  let sourceDone = $state(false)
  let voiceBackend = $state('pyttsx3')
  let voiceId = $state('')
  let voiceRate = $state(200)
  let voiceUrl = $state('')
  let voiceDuration = $state(0)
  let voiceSourcePath = $state('')
  let voiceLoading = $state(false)
  let voiceHistory = $state<string[]>([])
  let voiceHistoryIndex = $state(-1)
  let voiceOptions = $state<{
    voices: { id: string; name: string }[]
    backends: string[]
    voices_by_backend: Record<string, { id: string; name: string; installed?: boolean; status?: string }[]>
  }>({ voices: [], backends: [], voices_by_backend: {} })
  let backgroundUrl = $state('')
  let backgroundHistory = $state<string[]>([])
  let backgroundIndex = $state(-1)
  let backgroundLoading = $state(false)
  let backgroundSaveConfirm = $state(false)
  let backgroundSaved = $state(false)
  let previewOrientation = $state<'portrait' | 'landscape'>('portrait')
  let sidePreviewUrl = $state('')
  let sidePreviewLoading = $state(false)
  let backgroundMode = $state<'portrait' | 'landscape'>('portrait')
  let loadedSubredditIconUrl = $state('')
  let cardSavedUrl = $state('')
  let transcriptNarration = $state('')
  let transcriptWhisper = $state('')
  let transcriptConflicts = $state<{ type: string; narration: string; whisper: string }[]>([])
  let transcriptLoading = $state(false)
  let transcriptSame = $state(false)
  let transcriptAutoAdvance = $state(false)
  let transcriptResolved = $state<'narration' | 'whisper' | 'manual'>('narration')
  let transcriptManual = $state('')
  let timingChoice = $state<Record<number, 'keep' | 'realign'>>({})
  let subtitleForeground = $state('#ffffff')
  let subtitleBackground = $state('#000000')
  let subtitleFont = $state('Arial')
  let subtitleFonts = $state<string[]>(['Arial'])
  let subtitleTransparentBackground = $state(false)
  let subtitleTransparentStroke = $state(false)
  let subtitleSize = $state(64)
  let subtitleStrokeWidth = $state(2)
  let subtitleStrokeColor = $state('#000000')
  let subtitlePosition = $state('center')
  let subtitleMethod = $state('caption')
  let whisperModel = $state('tiny.en')
  let whisperDevice = $state('cpu')
  let whisperCompute = $state('float32')
  let whisperBeam = $state(10)
  let subtitleGrouping = $state<'word' | 'phrase' | 'custom'>('word')
  let subtitleWordsPerGroup = $state(3)
  let voiceSpeed = $state(1)
  const voiceSpeedDefaults: Record<string, number> = {
    pyttsx3: 1,
    piper: 1,
    kokoro: 1,
    gtts: 1,
    tiktok: 1,
  }
  let piperDownloadConfirm = $state(false)
  let piperDownloading = $state(false)
  let autosaveStatus = $state('Saved')
  let autosaveTimer: ReturnType<typeof setTimeout> | undefined
  let autosaveProjectId = ''
  let overwriteConfirm = $state(false)
  let renderCodec = $state('h264')
  let renderQuality = $state('standard')
  let renderHeight = $state(1080)
  let renderProgress = $state(0)
  let renderStatus = $state('')
  let renderJobId = $state('')
  let renderLog = $state<string[]>([])

  async function startRender() {
    renderStatus = 'Starting render process'
    renderProgress = 0
    try {
      const result = await request('/api/render/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          background_path: backgroundUrl.replace('/api/cache/file/background/', 'backend/.data/cache/background/'),
          audio_path: voiceUrl.replace('/api/cache/file/voice/', 'backend/.data/cache/voice/'),
          orientation: backgroundMode,
          codec: renderCodec,
          quality: renderQuality,
        }),
      })
      renderJobId = result.job_id
      const events = new EventSource(`/api/render/${renderJobId}/events`)
      events.onmessage = (event) => {
        const job = JSON.parse(event.data)
        renderLog = job.log ?? renderLog
        renderStatus = job.status === 'running'
          ? 'Encoding video'
          : job.status === 'queued'
            ? 'Queued'
            : job.status
        renderProgress = job.progress ?? 0
        if (job.status === 'done' || job.status === 'error') events.close()
      }
    } catch (cause) {
      renderStatus = cause instanceof Error ? cause.message : 'Render failed'
    }
  }

  function moveCrop(event: PointerEvent) {
    const target = event.currentTarget as HTMLElement
    const bounds = target.getBoundingClientRect()
    cropX = Math.round(Math.max(0, Math.min(100, ((event.clientX - bounds.left) / bounds.width) * 100)))
  }

  function dragCrop(event: PointerEvent) {
    const target = event.currentTarget as HTMLElement
    target.setPointerCapture(event.pointerId)
    moveCrop(event)
  }
  let cropX = $state(50)

  let visibleStages = $derived(
    stages.filter((stage) => !(customSourceText.trim() && (stage.id === 'narration' || stage.id === 'reddit_card')))
  )

  function stageIndex(id: string) {
    return visibleStages.findIndex((stage) => stage.id === id) + 1
  }

  function isStageDone(id: string) {
    if (id === 'source') return sourceDone
    if (id === 'narration') return Boolean(narrationText.trim())
    if (id === 'voice') return Boolean(voiceUrl)
    if (id === 'transcript_check') return Boolean(transcriptWhisper)
    if (id === 'background') return Boolean(backgroundUrl)
    if (id === 'subtitles') return Boolean(voiceUrl)
    if (id === 'reddit_card') return customSourceText.trim().length > 0 || Boolean(cardSavedUrl)
    if (id === 'render') return renderStatus === 'done'
    return false
  }

  $effect(() => {
    for (let index = 0; index < visibleStages.length - 1; index++) {
      if (isStageDone(visibleStages[index].id)) {
        highestUnlocked = Math.max(highestUnlocked, index + 2)
      }
    }
  })

  function unlockFromCurrent() {
    const index = visibleStages.findIndex((stage) => stage.id === activeStage)
    if (index >= 0) highestUnlocked = Math.max(highestUnlocked, index + 2)
  }

  function goNext() {
    if (!isStageDone(activeStage)) return
    const index = visibleStages.findIndex((stage) => stage.id === activeStage)
    if (index < 0 || index >= visibleStages.length - 1) return
    highestUnlocked = Math.max(highestUnlocked, index + 2)
    transcriptAutoAdvance = visibleStages[index + 1].id === 'transcript_check'
    selectStage(visibleStages[index + 1])
  }

  function goBack() {
    const index = visibleStages.findIndex((stage) => stage.id === activeStage)
    if (index > 0) activeStage = visibleStages[index - 1].id
  }

  function selectStage(stage: Stage) {
    if (customSourceText.trim() && (stage.id === 'narration' || stage.id === 'reddit_card')) return
    if (activeStage === 'voice' && stage.id !== 'voice' && voiceSourcePath) {
      finalizeVoice()
    }
    activeStage = stage.id
    if (stage.id === 'background' && voiceUrl && !backgroundUrl) generateBackground(false)
    if (stage.id === 'transcript_check' && voiceUrl && !transcriptNarration && !transcriptLoading) {
      compareTranscript()
    } else if (stage.id === 'transcript_check' && transcriptSame && transcriptAutoAdvance) {
      transcriptAutoAdvance = false
      goToStageAfter('transcript_check')
    }
  }

  function goToStageAfter(id: string) {
    const index = visibleStages.findIndex((stage) => stage.id === id)
    if (index >= 0 && index < visibleStages.length - 1) selectStage(visibleStages[index + 1])
  }

  async function loadVoiceOptions() {
    try {
      voiceOptions = await request('/api/voice/options')
      syncVoiceSelection()
    } catch {
      // Voice controls retain their defaults if options cannot be loaded.
    }
  }

  async function loadSubtitleFonts() {
    try {
      const result = await request('/api/subtitles/fonts')
      subtitleFonts = result.fonts ?? subtitleFonts
      if (!subtitleFonts.includes(subtitleFont) && subtitleFonts[0]) subtitleFont = subtitleFonts[0]
    } catch {
      // Keep a usable default font list.
    }
  }

  function syncVoiceSelection() {
    const choices = voiceOptions.voices_by_backend[voiceBackend] ?? voiceOptions.voices
    if (!choices.some((voice) => voice.id === voiceId)) {
      voiceId = choices[0]?.id ?? ''
    }
  }

  function voiceBackendLabel() {
    return `${voiceBackend} (${['gtts', 'tiktok'].includes(voiceBackend) ? 'online' : 'offline'})`
  }

  function changeVoiceBackend(event: Event) {
    voiceBackend = (event.currentTarget as HTMLSelectElement).value.split(' ')[0]
    voiceSpeed = voiceSpeedDefaults[voiceBackend] ?? 1
    piperDownloadConfirm = false
    syncVoiceSelection()
  }

  async function finalizeVoice() {
    try {
      await request('/api/voice/finalize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ used_path: voiceSourcePath }),
      })
    } catch {
      // Cleanup failure should not block stage navigation.
    }
  }

  async function downloadPiperVoice() {
    piperDownloading = true
    try {
      voiceOptions = await request('/api/voice/piper/download', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ voice: voiceId }),
      })
      piperDownloadConfirm = false
      syncVoiceSelection()
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Piper download failed'
    } finally {
      piperDownloading = false
    }
  }

  async function generateVoice() {
    voiceLoading = true
    try {
      const online = !['pyttsx3', 'piper', 'kokoro'].includes(voiceBackend)
      const result = await request('/api/voice/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: narrationText, backend: voiceBackend, voice: voiceId, rate: voiceRate, speed: voiceSpeed, online }),
      })
      if (online) {
        voiceHistory = voiceHistory.slice(0, voiceHistoryIndex + 1)
        voiceHistory = [...voiceHistory, result.url]
        voiceHistoryIndex = voiceHistory.length - 1
      } else {
        voiceHistory = []
        voiceHistoryIndex = -1
      }
      voiceUrl = result.url
      voiceDuration = result.duration
      voiceSourcePath = result.source_path ?? ''
      highestUnlocked = Math.max(highestUnlocked, stageIndex('background') + 1)
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Voice generation failed'
    } finally {
      voiceLoading = false
    }
  }

  async function generateBackground(reroll = false) {
    backgroundLoading = true
    try {
      const result = await request('/api/background/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ audio_path: voiceUrl ? voiceUrl.replace('/api/cache/file/voice/', 'backend/.data/cache/voice/') : '' }),
      })
      backgroundHistory = reroll ? [...backgroundHistory.slice(0, backgroundIndex + 1), result.url] : [result.url]
      backgroundIndex = backgroundHistory.length - 1
      backgroundUrl = result.url
      if (reroll) {
        backgroundSaved = false
        backgroundSaveConfirm = false
      }
      setTimeout(generateSidePreview, 0)
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Background generation failed'
    } finally {
      backgroundLoading = false
    }
  }

  function undoVoice() {
    if (voiceHistoryIndex > 0) {
      voiceHistoryIndex--
      voiceUrl = voiceHistory[voiceHistoryIndex]
    }
  }

  function redoVoice() {
    if (voiceHistoryIndex < voiceHistory.length - 1) {
      voiceHistoryIndex++
      voiceUrl = voiceHistory[voiceHistoryIndex]
    }
  }

  function undoBackground() {
    if (backgroundIndex > 0) {
      backgroundIndex--
      backgroundUrl = backgroundHistory[backgroundIndex]
    }
  }

  function redoBackground() {
    if (backgroundIndex < backgroundHistory.length - 1) {
      backgroundIndex++
      backgroundUrl = backgroundHistory[backgroundIndex]
    }
  }

  async function saveBackground() {
    if (!backgroundSaveConfirm) {
      backgroundSaveConfirm = true
      return
    }
    if (!backgroundUrl) {
      error = 'No background clip selected'
      return
    }
    try {
      await request('/api/background/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ selected_path: backgroundUrl.replace('/api/cache/file/background/', 'backend/.data/cache/background/') }),
      })
      backgroundSaveConfirm = false
      backgroundSaved = true
      backgroundHistory = [backgroundUrl]
      backgroundIndex = 0
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not save background'
    }
  }

  async function saveRedditCard() {
    try {
      const result = await request('/api/reddit-card/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          subreddit: loadedSubreddit || sourceSubreddit,
          title: sourceTitle,
          score: loadedScore,
          comment_count: loadedCommentCount,
          include_subreddit: cardSubreddit,
          include_title: cardTitle,
          include_score: cardScore,
          include_comments: cardComments,
          icon_url: loadedSubredditIconUrl,
        }),
      })
      cardSavedUrl = result.url
      sourceNotice = 'Reddit card saved as an image.'
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not save Reddit card'
    }
  }

  async function generateSidePreview() {
    if (!backgroundUrl) return
    sidePreviewLoading = true
    try {
      const result = await request('/api/preview/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          background_path: backgroundUrl.replace('/api/cache/file/background/', 'backend/.data/cache/background/'),
          audio_path: voiceUrl ? voiceUrl.replace('/api/cache/file/voice/', 'backend/.data/cache/voice/') : '',
          orientation: backgroundMode,
          crop_x: cropX / 100,
        }),
      })
      sidePreviewUrl = result.url
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Preview generation failed'
    } finally {
      sidePreviewLoading = false
    }
  }

  async function compareTranscript() {
    transcriptLoading = true
    try {
      const result = await request('/api/transcript/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          voice_path: voiceUrl ? voiceUrl.replace('/api/cache/file/voice/', 'backend/.data/cache/voice/') : '',
          narration: narrationText,
          model: whisperModel,
          device: whisperDevice,
          compute_type: whisperCompute,
          beam_size: whisperBeam,
        }),
      })
      transcriptNarration = result.narration
      transcriptWhisper = result.whisper
      transcriptConflicts = result.conflicts ?? []
      transcriptManual = result.narration
      transcriptSame = Boolean(result.same)
      if (transcriptSame) {
        transcriptResolved = 'narration'
        if (transcriptAutoAdvance) {
          transcriptAutoAdvance = false
          goToStageAfter('transcript_check')
        }
      }
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Transcript comparison failed'
    } finally {
      transcriptLoading = false
    }
  }

  async function loadSetup(forceOpen = false) {
    try {
      const info = await request('/api/setup')
      setupInfo = info
      setupOpen = forceOpen || !info.config_exists
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not load setup'
    } finally {
      setupLoading = false
    }
  }

  async function saveSetup() {
    if (!setupInfo) return
    setupSaving = true
    try {
      setupInfo = await request('/api/setup/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ values: setupInfo.config }),
      })
      setupOpen = false
      error = ''
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not save setup'
    } finally {
      setupSaving = false
    }
  }

  async function installDependencies() {
    setupInstalling = true
    try {
      const result = await request('/api/setup/dependencies', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm: true }),
      })
      if (setupInfo) setupInfo = { ...setupInfo, dependencies: result.status }
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not install dependencies'
    } finally {
      setupInstalling = false
    }
  }

  async function useSetupDefaults() {
    setupSaving = true
    try {
      setupInfo = await request('/api/setup/config/defaults', { method: 'POST' })
      error = ''
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not restore setup defaults'
    } finally {
      setupSaving = false
    }
  }

  async function openConfigure() {
    await loadSetup(true)
  }

  function requestRedditOverwrite() {
    if (customSourceText.trim()) overwriteConfirm = true
    else loadPost(true)
  }

  function confirmRedditOverwrite() {
    overwriteConfirm = false
    loadPost(true)
  }

  async function loadPost(forceReddit = false) {
    const url = sourceUrl.trim()
    const subreddit = sourceSubreddit.trim()
    const custom = forceReddit ? '' : customSourceText.trim()
    sourceLoading = true
    sourceNotice = !url && !subreddit && !custom
      ? 'No source inputs provided. Fetching a random post from the configured subreddits...'
      : url
        ? 'Loading Reddit post from URL...'
        : custom
          ? 'Using custom text as the source...'
          : `Loading a post from r/${subreddit}...`
    try {
      const result = await request('/api/source/load', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url,
          subreddit,
          custom_text: custom,
          mode: sourceMode,
          comment_count: commentCount,
        }),
      })
      sourceNotice = result.source === 'custom'
        ? 'Custom text source selected.'
        : result.title
          ? `Loaded: ${result.title}`
          : 'Reddit post loaded.'
      sourceDone = true
      sourceTitle = result.title ?? ''
      sourceBody = result.body ?? ''
      narrationText = result.source === 'custom'
        ? (result.text ?? '')
        : [result.title, result.body].filter(Boolean).join('\n\n')
      if (result.source === 'custom') activeStage = 'voice'
      if (result.source !== 'custom') {
        customSourceText = ''
        sourceUrl = result.url ?? url
        sourceSubreddit = result.subreddit_name ?? subreddit
        loadedSourceUrl = result.url ?? url
        loadedSubreddit = result.subreddit_name ?? subreddit
        loadedSubredditIconUrl = result.subreddit_icon_url ?? ''
        loadedScore = result.score ?? 0
        loadedCommentCount = result.comment_count ?? 0
        narrationText = result.text ?? narrationText
      }
    } catch (cause) {
      sourceNotice = cause instanceof Error ? cause.message : 'Could not load source'
    } finally {
      sourceLoading = false
    }
  }

  async function rerollPost() {
    sourceLoading = true
    sourceNotice = 'Rerolling Reddit post selection...'
    try {
      const result = await request('/api/source/load', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: sourceUrl.trim(),
          subreddit: sourceSubreddit.trim(),
          custom_text: '',
          mode: sourceMode,
          comment_count: commentCount,
        }),
      })
      sourceNotice = result.title ? `Rerolled to: ${result.title}` : 'Post reroll complete.'
      sourceDone = true
      sourceTitle = result.title ?? ''
      sourceBody = result.body ?? ''
      narrationText = [result.title, result.body].filter(Boolean).join('\n\n')
      sourceUrl = result.url ?? ''
      sourceSubreddit = result.subreddit_name ?? ''
      loadedSourceUrl = result.url ?? ''
      loadedSubreddit = result.subreddit_name ?? ''
      loadedSubredditIconUrl = result.subreddit_icon_url ?? ''
      loadedScore = result.score ?? 0
      loadedCommentCount = result.comment_count ?? 0
      narrationText = result.text ?? narrationText
      if (result.source === 'custom') activeStage = 'voice'
    } catch (cause) {
      sourceNotice = cause instanceof Error ? cause.message : 'Could not reroll post'
    } finally {
      sourceLoading = false
    }
  }

  async function request(path: string, options: RequestInit = {}) {
    const response = await fetch(path, options)
    if (!response.ok) {
      let detail = `${response.status} ${response.statusText}`
      try {
        const body = await response.json()
        detail = body.detail ?? detail
      } catch {
        // Keep the HTTP status as the fallback.
      }
      throw new Error(detail)
    }
    if (response.status === 204) return null
    return response.json()
  }

  async function loadProjects() {
    try {
      const health = await request('/api/health')
      backendStatus = health.status === 'ok' ? 'connected' : 'unavailable'
      projects = await request('/api/projects')
      if (!activeProject && projects.length) {
        activeProject = projects[0]
        autosaveProjectId = projects[0].id
        applyProjectSettings(projects[0])
      }
    } catch (cause) {
      backendStatus = 'unavailable'
      error = cause instanceof Error ? cause.message : 'Could not reach the backend'
    }
  }

  async function createProject() {
    const name = newProjectName.trim()
    if (!name) return
    try {
      const project = await request('/api/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, description: '' }),
      })
      projects = [project, ...projects]
      activeProject = project
      newProjectName = ''
      error = ''
      autosaveProjectId = project.id
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not create project'
    }
  }

  function applyProjectSettings(project: Project) {
    const settings = project.settings ?? {}
    sourceUrl = settings.sourceUrl ?? sourceUrl
    sourceSubreddit = settings.sourceSubreddit ?? sourceSubreddit
    customSourceText = settings.customSourceText ?? ''
    sourceMode = settings.sourceMode ?? 'body'
    commentCount = settings.commentCount ?? 5
    narrationText = settings.narrationText ?? ''
    voiceBackend = settings.voiceBackend ?? voiceBackend
    voiceId = settings.voiceId ?? voiceId
    voiceRate = settings.voiceRate ?? voiceRate
    voiceSpeed = settings.voiceSpeed ?? voiceSpeed
    voiceUrl = settings.voiceUrl ?? ''
    voiceSourcePath = settings.voiceSourcePath ?? ''
    backgroundUrl = settings.backgroundUrl ?? ''
    backgroundMode = settings.backgroundMode ?? 'portrait'
    cropX = settings.cropX ?? 50
    activeStage = settings.activeStage ?? 'source'
    highestUnlocked = settings.highestUnlocked ?? 1
  }

  function selectProject(project: Project) {
    activeProject = project
    autosaveProjectId = project.id
    applyProjectSettings(project)
  }

  function projectSnapshot() {
    return {
      activeStage,
      highestUnlocked,
      sourceDone,
      sourceUrl,
      sourceSubreddit,
      customSourceText,
      sourceMode,
      commentCount,
      narrationText,
      voiceBackend,
      voiceId,
      voiceRate,
      voiceSpeed,
      voiceUrl,
      voiceSourcePath,
      backgroundUrl,
      backgroundMode,
      cropX,
      subtitleForeground,
      subtitleBackground,
      subtitleFont,
      subtitleSize,
      subtitleStrokeWidth,
      subtitleStrokeColor,
      subtitlePosition,
      subtitleMethod,
      whisperModel,
      whisperDevice,
      whisperCompute,
      whisperBeam,
      subtitleGrouping,
      subtitleWordsPerGroup,
      subtitleTransparentBackground,
      subtitleTransparentStroke,
    }
  }

  async function saveActiveProject() {
    if (!activeProject) return
    try {
      const saved = await request(`/api/projects/${activeProject.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ settings: projectSnapshot() }),
      })
      activeProject = saved
      projects = projects.map((project) => project.id === saved.id ? saved : project)
      autosaveStatus = 'Saved'
    } catch (cause) {
      autosaveStatus = 'Save failed'
      error = cause instanceof Error ? cause.message : 'Could not save project'
    }
  }

  function scheduleAutosave(projectId: string) {
    if (!projectId) return
    autosaveStatus = 'Saving...'
    if (autosaveTimer) clearTimeout(autosaveTimer)
    autosaveTimer = setTimeout(saveActiveProject, 750)
  }

  async function deleteProject(project: Project) {
    if (!confirm(`Delete project "${project.name}"?`)) return
    try {
      await request(`/api/projects/${project.id}`, { method: 'DELETE' })
      projects = projects.filter((item) => item.id !== project.id)
      if (activeProject?.id === project.id) {
        activeProject = projects[0] ?? null
        autosaveProjectId = projects[0]?.id ?? ''
        if (projects[0]) applyProjectSettings(projects[0])
      }
    } catch (cause) {
      error = cause instanceof Error ? cause.message : 'Could not delete project'
    }
  }

  $effect(() => {
    projectSnapshot()
    scheduleAutosave(autosaveProjectId)
  })

  loadSetup()
  loadProjects()
  loadVoiceOptions()
  loadSubtitleFonts()
</script>

<svelte:head>
  <title>RedditVideoMaker Studio</title>
</svelte:head>

{#if setupOpen}
  <main class="setup-page">
    <section class="setup-card">
      <p class="eyebrow">First run setup</p>
      <h1>Configure RedditVideoMaker</h1>
      <p class="setup-intro">
        This creates the backend <code>backend.ini</code> used by the GUI pipeline.
        It does not modify or replace your existing <code>configure.py</code> or <code>premain.py</code>.
      </p>

      {#if setupLoading}
        <p>Loading setup...</p>
      {:else if setupInfo}
        <div class="setup-grid">
          <label>
            Output name
            <input bind:value={setupInfo.config.general.output_name} />
          </label>
          <label>
            Voice backend
            <select bind:value={setupInfo.config.tts.voice_backend}>
              <option value="pyttsx3">pyttsx3 (offline)</option>
              <option value="piper">Piper (offline)</option>
              <option value="kokoro">Kokoro (offline)</option>
              <option value="gtts">Google TTS (online)</option>
              <option value="tiktok">TikTok TTS (online)</option>
            </select>
          </label>
          <label>
            Subreddits
            <input bind:value={setupInfo.config.content.subreddits} />
          </label>
          <label>
            Whisper model
            <select bind:value={setupInfo.config.whisper.model}>
              <option value="tiny.en">tiny.en</option>
              <option value="base.en">base.en</option>
              <option value="small.en">small.en</option>
              <option value="medium.en">medium.en</option>
            </select>
          </label>
        </div>

        <div class="dependency-card">
          <strong>Python dependencies</strong>
          <p>
            Missing:
            {#if Array.isArray((setupInfo.dependencies as any).missing)}
              {((setupInfo.dependencies as any).missing as string[]).join(', ') || 'None'}
            {/if}
          </p>
          <button class="secondary" onclick={installDependencies} disabled={setupInstalling}>
            {setupInstalling ? 'Installing...' : 'Check/install dependencies'}
          </button>
        </div>

        <div class="setup-actions">
          <button class="secondary" onclick={useSetupDefaults} disabled={setupSaving}>Use defaults</button>
          <button class="primary" onclick={saveSetup} disabled={setupSaving}>
            {setupSaving ? 'Saving...' : 'Create backend.ini'}
          </button>
        </div>
      {/if}
    </section>
  </main>
{:else}
  <div class="app-shell">
  <aside class="project-sidebar">
    <div class="brand">
      <div class="brand-mark">R</div>
      <div>
        <strong>VideoMaker</strong>
        <span>Studio</span>
      </div>
    </div>

    <div class="sidebar-heading">
      <span>Projects</span>
      <span class="status-dot {backendStatus}" title="Backend {backendStatus}"></span>
    </div>

    <div class="project-list">
      {#if projects.length}
        {#each projects as project}
          <div class={`project-row ${activeProject?.id === project.id ? 'active' : ''}`} title={`At stage: ${project.settings?.activeStage ?? 'source'}`}>
            <button class="project-load" onclick={() => selectProject(project)} aria-label={`Load ${project.name}`}>
              <span class="project-icon">P</span>
              <span>{project.name}</span>
            </button>
            <button class="project-action" onclick={() => selectProject(project)} title={`Load project (at ${project.settings?.activeStage ?? 'source'})`} aria-label={`Load ${project.name}`}>💾</button>
            <button class="project-action" onclick={() => deleteProject(project)} title="Delete project" aria-label={`Delete ${project.name}`}>🗑</button>
          </div>
        {/each}
      {:else}
        <p class="empty-note">No projects yet.</p>
      {/if}
    </div>

    <form
      class="new-project"
      onsubmit={(event) => {
        event.preventDefault()
        createProject()
      }}
    >
      <input bind:value={newProjectName} placeholder="New project" aria-label="New project name" />
      <button type="submit" aria-label="Create project">+</button>
    </form>
  </aside>

  <main>
    <header class="topbar">
      <div>
        <p class="eyebrow">Project</p>
        <h1>{activeProject?.name ?? 'Untitled project'}</h1>
      </div>
      <div class="top-actions">
        <span class="backend-state {backendStatus}">
          {backendStatus === 'connected' ? 'Backend connected' : 'Backend unavailable'}
        </span>
        <span class="autosave-status">{autosaveStatus}</span>
        <button class="secondary" onclick={openConfigure}>Configure</button>
        <button class="secondary" onclick={saveActiveProject} disabled={!activeProject}>Save project</button>
      </div>
    </header>

    {#if error}
      <div class="error-banner">
        <span>{error}</span>
        <button onclick={() => (error = '')}>Dismiss</button>
      </div>
    {/if}

    <div class="workspace">
      <nav class="stage-nav" aria-label="Pipeline stages">
        {#each visibleStages as stage, index}
          <button
            class={activeStage === stage.id ? 'active' : ''}
            disabled={index + 1 > highestUnlocked}
            onclick={() => selectStage(stage)}
          >
            <span class="stage-number">{index + 1}</span>
            <span>
              <strong>{stage.label}</strong>
              <small>{stage.description}</small>
            </span>
          </button>
        {/each}
      </nav>

      <section class="editor">
        <div class="editor-heading">
          <div>
            <p class="eyebrow">Pipeline stage</p>
            <h2>{stages.find((stage) => stage.id === activeStage)?.label}</h2>
          </div>
          <button class="secondary">History</button>
        </div>

        {#if activeStage === 'source'}
          <div class="source-grid">
            <label>
              Reddit URL or post
              <input bind:value={sourceUrl} placeholder="https://reddit.com/r/... " />
            </label>
            <label>
              Subreddit
              <input bind:value={sourceSubreddit} placeholder="AskReddit" />
            </label>
            <div class="source-mode">
              <span>Post text mode</span>
              <label><input type="radio" name="source-mode" value="body" bind:group={sourceMode} /> Body mode</label>
              <label><input type="radio" name="source-mode" value="comments" bind:group={sourceMode} /> Comment mode</label>
              {#if sourceMode === 'comments'}
                <label>Top comments
                  <input type="number" min="1" max="50" bind:value={commentCount} />
                </label>
              {/if}
            </div>
            <label class="custom-source">
              Custom text or script
              <textarea
                bind:value={customSourceText}
                rows="10"
                placeholder="Paste or write a script to generate a video without selecting a Reddit post..."
              ></textarea>
              <small>When provided, this text will be used instead of Reddit source content.</small>
            </label>
            <div class="form-actions">
              {#if customSourceText.trim()}
                <button class="primary" onclick={() => loadPost(false)} disabled={sourceLoading}>
                  {sourceLoading ? 'Using...' : 'Use custom text'}
                </button>
                <button class="secondary" onclick={requestRedditOverwrite} disabled={sourceLoading}>Load post</button>
              {:else}
                <button class="primary" onclick={() => loadPost(false)} disabled={sourceLoading}>Load post</button>
              {/if}
            </div>
            {#if overwriteConfirm}
              <div class="confirm-dialog" role="alertdialog" aria-modal="true">
                <strong>Overwrite custom text?</strong>
                <p>Loading a Reddit post will replace the current custom text/script.</p>
                <div>
                  <button class="secondary" onclick={() => (overwriteConfirm = false)}>Cancel</button>
                  <button class="primary" onclick={confirmRedditOverwrite}>Overwrite and load post</button>
                </div>
              </div>
            {/if}
            {#if sourceNotice}
              <div class="source-notice" role="status">{sourceNotice}</div>
            {/if}
          </div>
        {:else if activeStage === 'narration'}
          <div class="narration-editor">
            {#if sourceTitle || sourceBody}
              <div class="source-summary">
                {#if sourceTitle}<strong>{sourceTitle}</strong>{/if}
                {#if sourceBody}<small>Title and post body extracted from the loaded source</small>{/if}
              </div>
            {/if}
            <label>
              Narration/TTS script — this text is fed directly into the TTS voice
              <textarea
                bind:value={narrationText}
                rows="22"
                placeholder="Load or enter source text, then edit the script that will be sent to Voice."
              ></textarea>
            </label>
            <div class="tts-warning">
              <strong>Direct TTS input</strong>
              <p>Exactly this Narration text will be sent to the selected TTS backend. It is not rewritten by the UI.</p>
            </div>
          </div>
        {:else if activeStage === 'voice'}
          <div class="voice-stage">
            <div class="voice-toolbar">
              <button class="primary" onclick={generateVoice} disabled={voiceLoading || !narrationText.trim()}>
                {voiceLoading ? 'Generating...' : 'Generate'}
              </button>
              <label>Backend
                <select value={voiceBackendLabel()} onchange={changeVoiceBackend}>
                  {#each voiceOptions.backends as backend}<option value={backend}>{backend}</option>{/each}
                  {#if !voiceOptions.backends.length}<option value="pyttsx3">pyttsx3</option>{/if}
                </select>
              </label>
              <label>Voice
                <select bind:value={voiceId}>
                  {#each (voiceOptions.voices_by_backend[voiceBackend] ?? voiceOptions.voices) as voice}
                    <option value={voice.id}>{voice.status ? `${voice.status} ` : ''}{voice.name}</option>
                  {/each}
                </select>
              </label>
              {#if voiceBackend === 'piper'}
                {#key voiceId}
                  {#if !(voiceOptions.voices_by_backend.piper ?? []).find((voice) => voice.id === voiceId)?.installed}
                    {#if piperDownloadConfirm}
                      <button class="primary" onclick={downloadPiperVoice} disabled={piperDownloading}>
                        {piperDownloading ? 'Downloading...' : 'Confirm download'}
                      </button>
                    {:else}
                      <button class="secondary" onclick={() => (piperDownloadConfirm = true)}>Download model</button>
                    {/if}
                  {/if}
                {/key}
                <label>Speed
                  <input type="number" min="0.25" max="3" step="0.05" bind:value={voiceSpeed} />
                </label>
              {:else if voiceBackend === 'kokoro'}
                <label>Speed
                  <input type="number" min="0.5" max="2" step="0.05" bind:value={voiceSpeed} />
                </label>
              {:else if voiceBackend === 'pyttsx3'}
                <label>Speed
                  <input type="number" min="0.5" max="2" step="0.05" bind:value={voiceSpeed} />
                </label>
              {:else}
                <label>Speed
                  <input type="number" value="1" disabled />
                  <small>Not supported by this backend</small>
                </label>
              {/if}
              {#if ['gtts', 'tiktok'].includes(voiceBackend)}
                <button class="secondary" onclick={undoVoice} disabled={voiceHistoryIndex <= 0}>Undo</button>
                <button class="secondary" onclick={redoVoice} disabled={voiceHistoryIndex >= voiceHistory.length - 1}>Redo</button>
              {/if}
            </div>
            <div class="audio-preview">
              {#if voiceUrl}
                <audio controls src={voiceUrl}></audio>
                <small>{voiceDuration ? `${voiceDuration.toFixed(1)} seconds` : 'Generated recording'}</small>
              {:else}
                <p>Generate a voice recording to preview it here.</p>
              {/if}
            </div>
          </div>
        {:else if activeStage === 'transcript_check'}
          <div class="transcript-check">
            <div class="transcript-actions">
              <button class="primary" onclick={compareTranscript} disabled={!voiceUrl || transcriptLoading}>
                {transcriptLoading ? 'Transcribing...' : 'Compare narration with Whisper'}
              </button>
              <span>{transcriptConflicts.length} differences</span>
            </div>
            {#if transcriptNarration || transcriptWhisper}
              {#if transcriptSame}
                <div class="transcript-same">
                  <strong>No differences found.</strong>
                  <p>Narration will be used for subtitles with Whisper timestamps.</p>
                </div>
              {/if}
              <div class="merge-columns">
                <section>
                  <h3>Narration (default)</h3>
                  <pre>{transcriptNarration}</pre>
                  <button class="secondary" onclick={() => (transcriptResolved = 'narration')}>Use narration</button>
                </section>
                <section>
                  <h3>Whisper output</h3>
                  <pre>{transcriptWhisper}</pre>
                  <button class="secondary" onclick={() => (transcriptResolved = 'whisper')}>Use Whisper</button>
                </section>
              </div>
              {#if transcriptConflicts.length}
                <div class="conflicts">
                  {#each transcriptConflicts as conflict, index}
                    <div class="conflict">
                      <strong>Conflict {index + 1}: {conflict.type}</strong>
                      <div><span>Narration: {conflict.narration || '(missing)'}</span><span>Whisper: {conflict.whisper || '(missing)'}</span></div>
                      <label><input type="radio" name={`timing-${index}`} bind:group={timingChoice[index]} value="keep" /> Keep Whisper timestamps</label>
                      <label><input type="radio" name={`timing-${index}`} bind:group={timingChoice[index]} value="realign" /> Realign timestamps</label>
                    </div>
                  {/each}
                </div>
              {/if}
              {#if !transcriptSame}
                <div class="manual-resolution">
                  <label><input type="radio" name="resolved-source" bind:group={transcriptResolved} value="manual" /> Manual resolution</label>
                  {#if transcriptResolved === 'manual'}
                    <textarea rows="8" bind:value={transcriptManual}></textarea>
                  {/if}
                </div>
              {/if}
            {/if}
          </div>
        {:else if activeStage === 'background'}
          <div class="background-stage">
            <div class="background-mode">
              <strong>Output mode</strong>
              <button class={backgroundMode === 'portrait' ? 'active' : ''} onclick={() => (backgroundMode = 'portrait')}>Portrait — crop landscape to 9:16</button>
              <button class={backgroundMode === 'landscape' ? 'active' : ''} onclick={() => (backgroundMode = 'landscape')}>Landscape — keep 16:9</button>
            </div>
            <div class="background-preview">
              {#if backgroundUrl}
                <div
                  class="crop-preview"
                  role="group"
                  aria-label="Portrait crop position"
                  onpointerdown={dragCrop}
                  onpointermove={(event) => { if (event.buttons) moveCrop(event) }}
                >
                  <video class="landscape" controls src={backgroundUrl}>
                    <track kind="captions" />
                  </video>
                  {#if backgroundMode === 'portrait'}<div class="crop-frame portrait" style={`left:${cropX}%`}></div>{/if}
                </div>
              {:else}
                <p>Generate a clip based on the Voice length.</p>
              {/if}
            </div>
            <aside class="background-options">
              <button class="primary" onclick={() => generateBackground(backgroundHistory.length > 0)} disabled={backgroundLoading || !voiceUrl}>
                {backgroundLoading ? 'Working...' : backgroundHistory.length ? 'Reroll?' : 'Generate'}
              </button>
              <button class="secondary" onclick={undoBackground} disabled={backgroundSaved || backgroundIndex <= 0}>Undo</button>
              <button class="secondary" onclick={redoBackground} disabled={backgroundSaved || backgroundIndex >= backgroundHistory.length - 1}>Redo</button>
              <button class="primary" onclick={saveBackground} disabled={backgroundSaved}>{backgroundSaveConfirm ? 'Confirm save' : backgroundSaved ? 'Saved' : 'Save'}</button>
              {#if backgroundSaveConfirm}<small>Confirm save? Other cached clips will be deleted.</small>{/if}
              {#if backgroundSaved}<small>Saved. Cached alternatives have been removed.</small>{/if}
              {#if backgroundMode === 'portrait'}
                <div class="crop-options-break"></div>
                <button class="secondary" onclick={() => (cropX = 50)}>Center crop</button>
              {/if}
            </aside>
          </div>
        {:else if activeStage === 'subtitles'}
          <div class="subtitles-stage">
            <div class="subtitle-options">
              <fieldset>
                <legend>Whisper / transcription</legend>
                <label>Model
                  <select bind:value={whisperModel}>
                    <option>tiny.en</option><option>base.en</option><option>small.en</option>
                    <option>medium.en</option><option>large-v3</option>
                  </select>
                </label>
                <label>Device
                  <select bind:value={whisperDevice}><option>cpu</option><option>cuda</option></select>
                </label>
                <label>Compute type
                  <select bind:value={whisperCompute}><option>float32</option><option>float16</option><option>int8</option></select>
                </label>
                <label>Beam size <input type="number" min="1" max="20" bind:value={whisperBeam} /></label>
              </fieldset>
              <fieldset>
                <legend>Subtitle text / grouping</legend>
                <label>Grouping
                  <select bind:value={subtitleGrouping}>
                    <option value="word">One word</option>
                    <option value="phrase">Phrase / segment</option>
                    <option value="custom">Custom word count</option>
                  </select>
                </label>
                {#if subtitleGrouping === 'custom'}
                  <label>Words per subtitle <input type="number" min="1" max="12" bind:value={subtitleWordsPerGroup} /></label>
                {/if}
              </fieldset>
              <fieldset>
                <legend>Appearance</legend>
                <label>Foreground <input type="color" bind:value={subtitleForeground} /></label>
                <label>Background <input type="color" bind:value={subtitleBackground} /></label>
                <label>Font
                  <select bind:value={subtitleFont}>
                    {#each subtitleFonts as font}<option value={font}>{font}</option>{/each}
                  </select>
                </label>
                <label>Font size <input type="number" min="12" max="160" bind:value={subtitleSize} /></label>
                <label>Stroke width <input type="number" min="0" max="20" step="0.5" bind:value={subtitleStrokeWidth} /></label>
                <label>Stroke color <input type="color" bind:value={subtitleStrokeColor} disabled={subtitleTransparentStroke} /></label>
                <label><input type="checkbox" bind:checked={subtitleTransparentStroke} /> Transparent stroke</label>
                <label><input type="checkbox" bind:checked={subtitleTransparentBackground} /> Transparent background</label>
                <label>Position
                  <select bind:value={subtitlePosition}><option>center</option><option>bottom</option><option>top</option></select>
                </label>
                <label>MoviePy method
                  <select bind:value={subtitleMethod}><option>caption</option><option>label</option></select>
                </label>
              </fieldset>
            </div>
            <div class="subtitle-preview {backgroundMode === 'portrait' ? 'portrait' : 'landscape'}" style={`--subtitle-bg:${subtitleBackground};--subtitle-fg:${subtitleForeground};`}>
              {#if backgroundUrl}
                <video muted loop autoplay src={backgroundUrl}></video>
              {:else}
                <div class="subtitle-preview-fallback"></div>
              {/if}
              <span
                style={`font-family:${subtitleFont};font-size:${subtitleSize}px;line-height:1.1;text-align:${subtitlePosition};color:${subtitleForeground};text-shadow:${subtitleTransparentStroke ? 'none' : `${subtitleStrokeWidth}px ${subtitleStrokeWidth}px ${subtitleStrokeWidth}px ${subtitleStrokeColor}`};padding:12px;background:${subtitleTransparentBackground ? 'transparent' : subtitleBackground};`}
              >{subtitleGrouping === 'word' ? 'Word preview' : subtitleGrouping === 'phrase' ? 'Phrase subtitle preview' : `${subtitleWordsPerGroup} word subtitle preview`}</span>
            </div>
          </div>
        {:else if activeStage === 'reddit_card'}
          <div class="reddit-card-stage">
            <aside class="card-options">
              <strong>Include in Reddit card</strong>
              <label><input type="checkbox" bind:checked={cardSubreddit} /> Subreddit</label>
              <label><input type="checkbox" bind:checked={cardTitle} /> Title</label>
              <label><input type="checkbox" bind:checked={cardScore} /> Upvotes karma</label>
              <label><input type="checkbox" bind:checked={cardComments} /> Comment count</label>
              <small>Beta: optional intro card shown while the title is read.</small>
            </aside>
            <div class="card-preview">
              <div class="reddit-card-dark">
                {#if cardSubreddit}
                  <div class="card-subreddit-row">
                    {#if loadedSubredditIconUrl}<img src={loadedSubredditIconUrl} alt="" />{/if}
                    <span class="card-subreddit">r/{loadedSubreddit || sourceSubreddit || 'subreddit'}</span>
                  </div>
                {/if}
                {#if cardTitle}<h3>{sourceTitle || 'Reddit post title'}</h3>{/if}
                <div class="card-stats">
                  {#if cardScore}<div class="karma"><b>▲</b><span>{loadedScore}</span><b>▼</b></div>{/if}
                  {#if cardComments}<span>{loadedCommentCount} comments</span>{/if}
                </div>
                {#if cardSavedUrl}<img class="saved-card" src={cardSavedUrl} alt="Saved Reddit card" />{/if}
              </div>
              <button class="primary card-save" onclick={saveRedditCard}>Save Reddit card as image</button>
            </div>
          </div>
        {:else}
          <div class="stage-placeholder">
            <div class="placeholder-icon">
              {stages.find((stage) => stage.id === activeStage)?.label?.slice(0, 1)}
            </div>
            <h3>{stages.find((stage) => stage.id === activeStage)?.description}</h3>
            {#if activeStage === 'render'}
              <div class="render-options render-stage">
                <label>Codec <select bind:value={renderCodec}><option value="h264">H.264 / libx264</option><option value="h265">H.265 / libx265</option><option value="vp9">VP9</option></select></label>
                <label>Quality <select bind:value={renderQuality}><option value="draft">Draft</option><option value="standard">Standard</option><option value="high">High</option></select></label>
                <div class="render-output"><strong>Output</strong><span>{backgroundMode === 'portrait' ? '1080 × 1920' : '1920 × 1080'}</span></div>
                <button class="primary" onclick={startRender} disabled={!backgroundUrl || !voiceUrl || renderStatus === 'running'}>Start render</button>
                {#if renderStatus}
                  <div class="render-progress">
                    <strong>{renderStatus}</strong>
                    <p>Preparing selected background and voice, applying orientation/crop, encoding, and muxing audio.</p>
                    <div><span style={`width:${renderProgress}%`}></span></div>
                    <small>{renderProgress}%</small>
                  </div>
                  {#if renderLog.length}
                    <pre class="render-log">{renderLog.join('\n')}</pre>
                  {/if}
                {/if}
                {#if renderStatus === 'done'}
                  <video class="rendered-player" controls src={`/api/render/${renderJobId}/file`}>
                    <track kind="captions" />
                  </video>
                  <a class="secondary" href={`/api/render/${renderJobId}/file`} target="_blank" rel="noreferrer">Open rendered video</a>
                {/if}
              </div>
            {:else}
              <p>This stage is not yet implemented; the shell is shown for the pipeline layout.</p>
            {/if}
          </div>
        {/if}
        <div class="stage-navigation">
          <button class="secondary" onclick={goBack} disabled={stageIndex(activeStage) === 1}>Back</button>
          <button class="primary" onclick={goNext} disabled={!isStageDone(activeStage) || stageIndex(activeStage) === visibleStages.length}>
            Next
          </button>
        </div>
      </section>
      {#if stageIndex(activeStage) >= stageIndex('background')}
        <aside class="preview-panel">
          <div class="preview-heading">
            <div><p class="eyebrow">Low-quality preview</p><strong>{backgroundMode}</strong></div>
          </div>
          <button class="primary preview-render" onclick={generateSidePreview} disabled={!backgroundUrl || sidePreviewLoading}>
            {sidePreviewLoading ? 'Rendering...' : 'Generate preview'}
          </button>
          <div class="side-preview-media {backgroundMode}">
            {#if sidePreviewUrl}
              <video controls src={sidePreviewUrl}>
                <track kind="captions" />
              </video>
            {:else}
              <p>Generate a low-quality preview</p>
            {/if}
          </div>
        </aside>
      {/if}
    </div>
  </main>
</div>
{/if}
