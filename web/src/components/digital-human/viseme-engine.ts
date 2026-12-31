import type { OculusViseme, VisemeStep } from './types'

export const ALL_VISEMES: OculusViseme[] = [
  'viseme_sil', 'viseme_PP', 'viseme_FF', 'viseme_TH', 'viseme_DD',
  'viseme_kk', 'viseme_CH', 'viseme_SS', 'viseme_nn', 'viseme_RR',
  'viseme_aa', 'viseme_E', 'viseme_I', 'viseme_O', 'viseme_U',
]

// Lightweight multilingual text-to-Oculus-viseme mapper supporting English, Hinglish, and Hindi (Devanagari).
const DIGRAPHS: [string, OculusViseme][] = [
  ['ch', 'viseme_CH'], ['sh', 'viseme_CH'], ['zh', 'viseme_CH'],
  ['th', 'viseme_TH'], ['dh', 'viseme_TH'], ['ph', 'viseme_FF'],
  ['bh', 'viseme_PP'], ['kh', 'viseme_kk'], ['gh', 'viseme_kk'],
  ['ng', 'viseme_nn'], ['oo', 'viseme_U'], ['ee', 'viseme_I'],
  ['aa', 'viseme_aa'], ['ai', 'viseme_E'], ['au', 'viseme_O'],
  ['ou', 'viseme_O'],
]

const CHAR_MAP: Record<string, OculusViseme> = {
  // English / Hinglish Latin
  a: 'viseme_aa', e: 'viseme_E', i: 'viseme_I', o: 'viseme_O', u: 'viseme_U', y: 'viseme_I',
  p: 'viseme_PP', b: 'viseme_PP', m: 'viseme_PP',
  f: 'viseme_FF', v: 'viseme_FF', w: 'viseme_U',
  t: 'viseme_DD', d: 'viseme_DD', l: 'viseme_DD',
  n: 'viseme_nn', r: 'viseme_RR',
  k: 'viseme_kk', g: 'viseme_kk', q: 'viseme_kk', c: 'viseme_kk',
  s: 'viseme_SS', z: 'viseme_SS', x: 'viseme_SS',
  j: 'viseme_CH', h: 'viseme_aa',
  // Hindi (Devanagari)
  'अ': 'viseme_aa', 'आ': 'viseme_aa', 'ा': 'viseme_aa',
  'इ': 'viseme_I', 'ई': 'viseme_I', 'ि': 'viseme_I', 'ी': 'viseme_I',
  'उ': 'viseme_U', 'ऊ': 'viseme_U', 'ु': 'viseme_U', 'ू': 'viseme_U',
  'ए': 'viseme_E', 'ऐ': 'viseme_E', 'े': 'viseme_E', 'ै': 'viseme_E',
  'ओ': 'viseme_O', 'औ': 'viseme_O', 'ो': 'viseme_O', 'ौ': 'viseme_O',
  'प': 'viseme_PP', 'फ': 'viseme_FF', 'ब': 'viseme_PP', 'भ': 'viseme_PP', 'म': 'viseme_PP',
  'त': 'viseme_TH', 'थ': 'viseme_TH', 'द': 'viseme_TH', 'ध': 'viseme_TH', 'न': 'viseme_nn',
  'ट': 'viseme_DD', 'ठ': 'viseme_DD', 'ड': 'viseme_DD', 'ढ': 'viseme_DD', 'ल': 'viseme_DD',
  'क': 'viseme_kk', 'ख': 'viseme_kk', 'ग': 'viseme_kk', 'घ': 'viseme_kk',
  'च': 'viseme_CH', 'छ': 'viseme_CH', 'ज': 'viseme_CH', 'झ': 'viseme_CH', 'श': 'viseme_CH', 'ष': 'viseme_CH',
  'स': 'viseme_SS', 'र': 'viseme_RR', 'व': 'viseme_FF', 'य': 'viseme_I', 'ह': 'viseme_aa',
}

/** Convert an English, Hindi, or Hinglish sentence into timed Oculus visemes with natural pauses. */
export function textToVisemeSequence(text: string): VisemeStep[] {
  const clean = (text || '').trim().toLowerCase()
  if (!clean) return []

  const steps: VisemeStep[] = []
  let i = 0
  while (i < clean.length) {
    const ch = clean[i]
    if (ch === '.' || ch === '?' || ch === '!' || ch === '।') {
      steps.push({ viseme: 'viseme_sil', duration: 0.24, weight: 0 })
      i += 1
      continue
    }
    if (ch === ',' || ch === ';' || ch === ':' || ch === '—' || ch === '-') {
      steps.push({ viseme: 'viseme_sil', duration: 0.14, weight: 0 })
      i += 1
      continue
    }
    if (ch === ' ') {
      steps.push({ viseme: 'viseme_sil', duration: 0.045, weight: 0 })
      i += 1
      continue
    }

    const pair = clean.slice(i, i + 2)
    const dig = DIGRAPHS.find(([d]) => d === pair)
    if (dig) {
      steps.push({ viseme: dig[1], duration: 0.075, weight: 0.85 })
      i += 2
      continue
    }

    const v = CHAR_MAP[ch]
    if (v) {
      const isVowel = v === 'viseme_aa' || v === 'viseme_E' || v === 'viseme_I' || v === 'viseme_O' || v === 'viseme_U'
      steps.push({ viseme: v, duration: isVowel ? 0.08 : 0.055, weight: isVowel ? 0.9 : 0.72 })
    }
    i += 1
  }

  // Collapse adjacent identical visemes for smooth coarticulation
  const merged: VisemeStep[] = []
  for (const s of steps) {
    const prev = merged[merged.length - 1]
    if (prev && prev.viseme === s.viseme) {
      prev.duration = Math.min(0.28, prev.duration + s.duration * 0.65)
      prev.weight = Math.max(prev.weight, s.weight)
    } else {
      merged.push({ ...s })
    }
  }
  return merged
}

export class VisemeController {
  private seq: VisemeStep[] = []
  private totalDuration = 0
  private elapsed = 0
  private active = false
  public currentViseme: OculusViseme = 'viseme_sil'
  public currentWeight = 0
  public lastDriftMs = 0

  /** Start speaking a new utterance using its text aligned to real audio playback. */
  start(text: string) {
    this.seq = textToVisemeSequence(text)
    this.totalDuration = this.seq.reduce((sum, s) => sum + s.duration, 0)
    this.elapsed = 0
    this.lastDriftMs = 0
    this.active = this.seq.length > 0
  }

  /** Immediately stop speech and close the mouth naturally (e.g. interruption). */
  stop() {
    this.active = false
    this.seq = []
    this.totalDuration = 0
    this.elapsed = 0
    this.currentViseme = 'viseme_sil'
    this.currentWeight = 0
    this.lastDriftMs = 0
  }

  /**
   * Sample the active viseme & weight for this frame.
   * When `audioTimeSec` and `audioDurationSec` are provided from the actual audio
   * playback clock, samples proportionally to the real audio duration (zero drift!).
   */
  update(
    dt: number,
    speaking: boolean,
    audioLevel: number,
    audioTimeSec?: number,
    audioDurationSec?: number,
  ): { viseme: OculusViseme; weight: number } {
    if (!speaking) {
      if (this.active) this.stop()
      this.currentViseme = 'viseme_sil'
      this.currentWeight = 0
      return { viseme: 'viseme_sil', weight: 0 }
    }

    const energy = audioLevel > 0.015 ? Math.min(1, audioLevel * 2.5) : 0.78
    if (!this.active || this.seq.length === 0 || this.totalDuration <= 0) {
      this.currentViseme = audioLevel > 0.02 ? 'viseme_aa' : 'viseme_sil'
      this.currentWeight = audioLevel > 0.02 ? energy * 0.6 : 0
      return { viseme: this.currentViseme, weight: this.currentWeight }
    }

    // Authoritative audio playback clock when available
    let sampleTime = this.elapsed + dt
    if (
      audioTimeSec !== undefined &&
      audioDurationSec !== undefined &&
      audioDurationSec > 0.05
    ) {
      const scaled = (Math.min(audioTimeSec, audioDurationSec) / audioDurationSec) * this.totalDuration
      this.lastDriftMs = Math.round(Math.abs(scaled - sampleTime) * 1000)
      sampleTime = scaled
    }
    this.elapsed = sampleTime

    let acc = 0
    for (const step of this.seq) {
      acc += step.duration
      if (this.elapsed <= acc) {
        this.currentViseme = step.viseme
        this.currentWeight = step.weight * energy
        return { viseme: this.currentViseme, weight: this.currentWeight }
      }
    }

    // Close mouth cleanly at the end of utterance
    this.currentViseme = 'viseme_sil'
    this.currentWeight = 0
    return { viseme: 'viseme_sil', weight: 0 }
  }
}
