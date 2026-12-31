// Zero-cost browser voice using the built-in Web Speech API:
// - STT: SpeechRecognition / webkitSpeechRecognition (no Sarvam STT credits)
// - TTS: window.speechSynthesis (no Sarvam TTS credits)

interface SpeechRecognitionAlternativeLike {
  transcript: string
  confidence?: number
}

interface SpeechRecognitionResultLike {
  isFinal: boolean
  length: number
  [index: number]: SpeechRecognitionAlternativeLike
}

export interface UtteranceBuffer {
  utterance_id: number
  final_segments: string[]
  current_interim_segment: string
  recognition_alternatives: string[]
  speech_start_time: number | null
  speech_end_time: number | null
  recognition_confidence: number[]
  submission_status: 'idle' | 'buffering' | 'submitted'
}

interface SpeechRecognitionEventLike {
  resultIndex: number
  results: ArrayLike<SpeechRecognitionResultLike>
}

interface SpeechRecognitionLike {
  lang: string
  continuous: boolean
  interimResults: boolean
  maxAlternatives?: number
  onstart: (() => void) | null
  onspeechstart: (() => void) | null
  onresult: ((event: SpeechRecognitionEventLike) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
  abort: () => void
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike

function getCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor
    webkitSpeechRecognition?: SpeechRecognitionCtor
  }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export function hasBrowserSTT(): boolean {
  return getCtor() !== null
}

export function hasBrowserTTS(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window && typeof SpeechSynthesisUtterance !== 'undefined'
}

export class BrowserSTT {
  private readonly rec: SpeechRecognitionLike
  private running = false
  private shouldRun = false
  private readonly onTranscript: (text: string, confidence?: number) => void
  private readonly onError?: (error: string) => void
  private utteranceSeq = 0
  private buffer: UtteranceBuffer = {
    utterance_id: 0,
    final_segments: [],
    current_interim_segment: '',
    recognition_alternatives: [],
    speech_start_time: null,
    speech_end_time: null,
    recognition_confidence: [],
    submission_status: 'idle',
  }
  private lastSubmittedKey = ''
  private lastSubmittedAt = 0
  private lastEventAt = Date.now()
  private flushTimer: number | null = null
  private interimTimer: number | null = null
  private restartTimer: number | null = null
  private watchdogTimer: number | null = null
  private readonly debounceMs: number

  constructor(options: {
    lang?: string
    debounceMs?: number
    onTranscript: (text: string, confidence?: number) => void
    onError?: (error: string) => void
  }) {
    const Ctor = getCtor()
    if (!Ctor) throw new Error('Browser SpeechRecognition is not available')
    this.onTranscript = options.onTranscript
    this.onError = options.onError
    this.debounceMs = options.debounceMs ?? 450
    const rec = new Ctor()
    rec.lang = options.lang ?? 'en-IN'
    rec.continuous = true
    rec.interimResults = true
    rec.maxAlternatives = 3

    rec.onstart = () => {
      this.running = true
      this.lastEventAt = Date.now()
      console.debug('[BrowserSTT] started')
    }

    rec.onspeechstart = () => {
      this.lastEventAt = Date.now()
    }

    rec.onresult = (event) => {
      this.lastEventAt = Date.now()
      let addedFinal = false
      let interimText = ''
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i]
        const alt = res[0]
        const text = alt?.transcript?.trim()
        if (!text || !/[\w\u0900-\u097f]/.test(text)) continue
        if (this.buffer.speech_start_time === null) {
          this.utteranceSeq += 1
          this.buffer.utterance_id = this.utteranceSeq
          this.buffer.speech_start_time = Date.now()
          this.buffer.submission_status = 'buffering'
        }
        // Capture alternate hypotheses (res[1..n]) for Layer A speech recovery.
        const altCount = Math.min(3, res.length || 1)
        for (let a = 1; a < altCount; a++) {
          const altText = res[a]?.transcript?.trim()
          if (altText && !this.buffer.recognition_alternatives.includes(altText)) {
            this.buffer.recognition_alternatives.push(altText)
          }
        }
        if (res.isFinal) {
          const last = this.buffer.final_segments[this.buffer.final_segments.length - 1]
          // Deduplicate repeated identical final segments across Chrome restarts.
          if (!last || last.toLowerCase() !== text.toLowerCase()) {
            this.buffer.final_segments.push(text)
          }
          if (typeof alt?.confidence === 'number' && alt.confidence > 0) {
            this.buffer.recognition_confidence.push(alt.confidence)
          }
          this.buffer.speech_end_time = Date.now()
          addedFinal = true
        } else {
          interimText = interimText ? `${interimText} ${text}` : text
        }
      }

      if (addedFinal) {
        this.buffer.current_interim_segment = ''
        if (this.interimTimer !== null) {
          window.clearTimeout(this.interimTimer)
          this.interimTimer = null
        }
        const preview = this.buffer.final_segments.join(' ').trim()
        const isShortSingleReply = /^\W*(?:yes|yeah|yep|no|nope|nah|now|later|skip|keep|cash|upi|ok|okay|haan|nahi|abhi|kal|aaj)\W*$/i.test(preview)
        const delay = isShortSingleReply ? 200 : this.debounceMs
        if (this.flushTimer !== null) window.clearTimeout(this.flushTimer)
        this.flushTimer = window.setTimeout(() => {
          this.flushTimer = null
          this.flushPending()
        }, delay)
        return
      }

      // Chrome Web Speech often stalls on short single words ("now", "skip", "yes")
      // without ever emitting isFinal: true. Promote stalled interim text after 1.6s
      // WITHOUT overwriting any accumulated final_segments.
      if (interimText) {
        this.buffer.current_interim_segment = interimText
        if (this.interimTimer !== null) window.clearTimeout(this.interimTimer)
        this.interimTimer = window.setTimeout(() => {
          this.interimTimer = null
          const stalled = this.buffer.current_interim_segment.trim()
          this.buffer.current_interim_segment = ''
          if (!stalled || !this.shouldRun) return
          const hadFinals = this.buffer.final_segments.length > 0
          const last = this.buffer.final_segments[this.buffer.final_segments.length - 1]
          if (!last || last.toLowerCase() !== stalled.toLowerCase()) {
            this.buffer.final_segments.push(stalled)
          }
          this.flushPending()
          // Only cycle recognition when no multi-chunk sentence is actively being merged.
          if (this.running && !hadFinals) {
            try {
              this.rec.stop()
            } catch {
              // Ignore; onend restarts automatically.
            }
          }
        }, 1600)
      }
    }

    rec.onerror = (event) => {
      this.lastEventAt = Date.now()
      console.debug('[BrowserSTT] error:', event.error)
      if (event.error === 'no-speech' || event.error === 'aborted') return
      this.onError?.(event.error)
    }

    rec.onend = () => {
      this.running = false
      this.lastEventAt = Date.now()
      console.debug('[BrowserSTT] ended (shouldRun=' + this.shouldRun + ')')
      if (!this.shouldRun) return
      // Chrome often throws InvalidStateError if start() is called synchronously inside onend.
      // Retry cleanly on a short timer so the mic NEVER dies permanently mid-call!
      this.scheduleRestart(180)
    }

    this.rec = rec
  }

  /** Recycle the recognition stream if Chrome has silently stalled without firing events. */
  nudge(staleMs = 5000) {
    if (!this.shouldRun) return
    if (!this.running) {
      this.scheduleRestart(100)
      return
    }
    if (Date.now() - this.lastEventAt > staleMs) {
      console.debug('[BrowserSTT] recycling stale recognition stream')
      try {
        this.rec.abort()
      } catch {
        this.running = false
        this.scheduleRestart(200)
      }
    }
  }

  private ensureWatchdog() {
    if (this.watchdogTimer !== null) return
    this.watchdogTimer = window.setInterval(() => {
      if (!this.shouldRun) return
      this.nudge(12_000)
    }, 5000)
  }

  private scheduleRestart(delayMs: number) {
    if (!this.shouldRun || this.restartTimer !== null) return
    this.restartTimer = window.setTimeout(() => {
      this.restartTimer = null
      if (!this.shouldRun || this.running) return
      try {
        this.rec.start()
        this.running = true
      } catch {
        // Still tearing down: retry gently so voice never gets stuck dead mid-call.
        if (this.shouldRun) this.scheduleRestart(Math.min(1200, delayMs + 250))
      }
    }, delayMs)
  }

  start() {
    this.shouldRun = true
    this.lastEventAt = Date.now()
    this.ensureWatchdog()
    if (this.running) return
    try {
      this.rec.start()
      this.running = true
    } catch {
      this.scheduleRestart(250)
    }
  }

  private flushPending() {
    const combined = this.buffer.final_segments.join(' ').trim()
    const confs = this.buffer.recognition_confidence
    const avgConf = confs.length ? confs.reduce((a, b) => a + b, 0) / confs.length : undefined
    this.buffer = {
      utterance_id: this.utteranceSeq,
      final_segments: [],
      current_interim_segment: '',
      recognition_alternatives: [],
      speech_start_time: null,
      speech_end_time: null,
      recognition_confidence: [],
      submission_status: 'submitted',
    }
    if (!combined) return
    const key = combined.toLowerCase()
    const now = Date.now()
    // Deduplicate rapid duplicate emissions from Chrome restarts.
    if (key === this.lastSubmittedKey && now - this.lastSubmittedAt < 900) return
    this.lastSubmittedKey = key
    this.lastSubmittedAt = now
    this.onTranscript(combined, avgConf)
  }

  private clearTimers() {
    if (this.restartTimer !== null) {
      window.clearTimeout(this.restartTimer)
      this.restartTimer = null
    }
    if (this.flushTimer !== null) {
      window.clearTimeout(this.flushTimer)
      this.flushTimer = null
    }
    if (this.interimTimer !== null) {
      window.clearTimeout(this.interimTimer)
      this.interimTimer = null
    }
    if (this.watchdogTimer !== null) {
      window.clearInterval(this.watchdogTimer)
      this.watchdogTimer = null
    }
    this.buffer.current_interim_segment = ''
  }

  stop() {
    this.shouldRun = false
    this.clearTimers()
    if (!this.running) return
    try {
      this.rec.stop()
    } catch {
      // Ignore if already stopped.
    }
    this.running = false
    this.flushPending()
  }

  close() {
    this.shouldRun = false
    this.clearTimers()
    this.buffer = {
      utterance_id: this.utteranceSeq,
      final_segments: [],
      current_interim_segment: '',
      recognition_alternatives: [],
      speech_start_time: null,
      speech_end_time: null,
      recognition_confidence: [],
      submission_status: 'idle',
    }
    this.rec.onstart = null
    this.rec.onspeechstart = null
    this.rec.onresult = null
    this.rec.onerror = null
    this.rec.onend = null
    try {
      this.rec.abort()
    } catch {
      // Ignore.
    }
    this.running = false
  }
}

let activeUtterance: SpeechSynthesisUtterance | null = null
let activeSpeechGen = 0

export function currentSpeechGen(): number {
  return activeSpeechGen
}

function pickVoice(language?: string): SpeechSynthesisVoice | null {
  if (!hasBrowserTTS()) return null
  const voices = window.speechSynthesis.getVoices()
  if (!voices.length) return null
  const target = (language === 'hi-IN' ? 'hi-IN' : 'en-IN').toLowerCase()
  return (
    voices.find((v) => v.lang.toLowerCase() === target) ??
    voices.find((v) => v.lang.toLowerCase().startsWith(target.split('-')[0])) ??
    voices.find((v) => v.lang.toLowerCase().startsWith('en')) ??
    voices[0]
  )
}

export function stopLocalSpeech(): boolean {
  activeSpeechGen += 1
  if (!hasBrowserTTS()) return false
  const wasSpeaking = activeUtterance !== null || window.speechSynthesis.speaking
  activeUtterance = null
  if (wasSpeaking) {
    try {
      window.speechSynthesis.cancel()
    } catch {
      // Ignore.
    }
  }
  return wasSpeaking
}

export function speakLocal(text: string, language?: string, onStart?: () => void): Promise<void> {
  if (!hasBrowserTTS() || !text.trim()) return Promise.resolve()
  stopLocalSpeech()
  const myGen = activeSpeechGen
  return new Promise<void>((resolve) => {
    let settled = false
    let started = false
    const triggerStart = () => {
      if (started || myGen !== activeSpeechGen) return
      started = true
      onStart?.()
    }
    const finish = () => {
      if (settled) return
      settled = true
      window.clearTimeout(watchdog)
      if (activeUtterance === utter) activeUtterance = null
      resolve()
    }
    const maxMs = Math.max(2500, Math.min(18000, text.length * 75))
    const watchdog = window.setTimeout(finish, maxMs)

    const utter = new SpeechSynthesisUtterance(text)
    const voice = pickVoice(language)
    if (voice) utter.voice = voice
    utter.lang = language === 'hi-IN' ? 'hi-IN' : 'en-IN'
    utter.rate = 1.02
    activeUtterance = utter
    utter.onstart = () => {
      if (myGen !== activeSpeechGen) {
        try {
          window.speechSynthesis.cancel()
        } catch {
          // Ignore.
        }
        finish()
        return
      }
      triggerStart()
    }
    utter.onend = finish
    utter.onerror = finish
    try {
      if (window.speechSynthesis.paused) window.speechSynthesis.resume()
      window.speechSynthesis.speak(utter)
      // Fallback: start speaking immediately if browser delays or skips onstart
      window.setTimeout(triggerStart, 80)
    } catch {
      finish()
    }
  })
}
