import * as THREE from 'three'
import type { AttentionTarget, HumanAction, HumanEmotion, OculusViseme } from '../types'
import { ALL_VISEMES, VisemeController } from '../viseme-engine'
import { AttentionController } from './attention-controller'
import { BlinkController } from './blink-controller'

const damp = (cur: number, target: number, lambda: number, dt: number) =>
  THREE.MathUtils.lerp(cur, target, 1 - Math.exp(-lambda * dt))

export interface MorphMeshEntry {
  mesh: THREE.Mesh
  dict: Record<string, number>
  influences: number[]
}

export interface HumanBones {
  head: THREE.Object3D | null
  neck: THREE.Object3D | null
  spine: THREE.Object3D | null
  spine1: THREE.Object3D | null
  spine2: THREE.Object3D | null
  leftEye: THREE.Object3D | null
  rightEye: THREE.Object3D | null
  leftShoulder: THREE.Object3D | null
  rightShoulder: THREE.Object3D | null
  leftArm: THREE.Object3D | null
  rightArm: THREE.Object3D | null
  leftForeArm: THREE.Object3D | null
  rightForeArm: THREE.Object3D | null
}

// Partial-intensity, realistic ARKit emotional presets (never exaggerated cartoon smiles!)
const EMOTION_MORPHS: Record<HumanEmotion, Record<string, number>> = {
  NEUTRAL: { mouthSmileLeft: 0.08, mouthSmileRight: 0.08 },
  FRIENDLY: { mouthSmileLeft: 0.28, mouthSmileRight: 0.28, cheekSquintLeft: 0.14, cheekSquintRight: 0.14, browOuterUpLeft: 0.06, browOuterUpRight: 0.06 },
  HAPPY: { mouthSmileLeft: 0.56, mouthSmileRight: 0.56, cheekSquintLeft: 0.36, cheekSquintRight: 0.36, eyeSquintLeft: 0.2, eyeSquintRight: 0.2, browOuterUpLeft: 0.1, browOuterUpRight: 0.1 },
  CURIOUS: { browOuterUpLeft: 0.24, browOuterUpRight: 0.1, mouthSmileLeft: 0.14, mouthSmileRight: 0.14, eyeWideLeft: 0.1, eyeWideRight: 0.1 },
  THINKING: { browDownLeft: 0.16, browDownRight: 0.16, browInnerUp: 0.14, mouthPressLeft: 0.14, mouthPressRight: 0.14, mouthSmileLeft: 0.03, mouthSmileRight: 0.03 },
  CONFUSED: { browInnerUp: 0.3, browDownLeft: 0.22, browOuterUpRight: 0.24, mouthFrownLeft: 0.1, mouthFrownRight: 0.1 },
  CONCERNED: { browInnerUp: 0.38, eyeSquintLeft: 0.12, eyeSquintRight: 0.12, mouthFrownLeft: 0.16, mouthFrownRight: 0.16 },
  APOLOGETIC: { browInnerUp: 0.44, mouthFrownLeft: 0.22, mouthFrownRight: 0.22 },
  CONFIDENT: { mouthSmileLeft: 0.24, mouthSmileRight: 0.24, browOuterUpLeft: 0.08, browOuterUpRight: 0.08 },
  SURPRISED: { browInnerUp: 0.38, browOuterUpLeft: 0.4, browOuterUpRight: 0.4, eyeWideLeft: 0.36, eyeWideRight: 0.36 },
  RELIEVED: { mouthSmileLeft: 0.36, mouthSmileRight: 0.36, cheekSquintLeft: 0.2, cheekSquintRight: 0.2, browInnerUp: 0.08 },
}

const EMOTION_KEYS = [
  'mouthSmileLeft', 'mouthSmileRight', 'cheekSquintLeft', 'cheekSquintRight',
  'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight',
  'browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight',
  'mouthFrownLeft', 'mouthFrownRight', 'mouthPressLeft', 'mouthPressRight',
]

export interface DemoStage {
  label: string
  emotion: HumanEmotion
  attention: AttentionTarget
  speaking: boolean
  listening: boolean
  speechText?: string
  action?: HumanAction
}

/** Complete 30-second simulated conversation sequence (no real booking created). */
export function sampleDemoSequence(t: number): DemoStage | null {
  if (t < 0 || t >= 30) return null
  if (t < 5) {
    return {
      label: 'DEMO 1/6 · Greeting',
      emotion: 'FRIENDLY',
      attention: 'USER_CAMERA',
      speaking: true,
      listening: false,
      speechText: 'Good afternoon! I am Aira. Where would you like to travel today?',
      action: t < 1.2 ? 'nod' : 'none',
    }
  }
  if (t < 10) {
    return {
      label: 'DEMO 2/6 · Listening',
      emotion: 'CURIOUS',
      attention: 'USER_CAMERA',
      speaking: false,
      listening: true,
      action: t > 7.2 && t < 8.6 ? 'nod' : 'none',
    }
  }
  if (t < 15) {
    return {
      label: 'DEMO 3/6 · Entering Route',
      emotion: 'THINKING',
      attention: 'KEYBOARD',
      speaking: false,
      listening: false,
      action: 'typing',
    }
  }
  if (t < 20) {
    return {
      label: 'DEMO 4/6 · Checking Drivers',
      emotion: 'THINKING',
      attention: 'COMPUTER_SCREEN',
      speaking: false,
      listening: false,
      action: 'typing',
    }
  }
  if (t < 25) {
    return {
      label: 'DEMO 5/6 · Explaining Fare',
      emotion: 'CONFIDENT',
      attention: 'USER_CAMERA',
      speaking: true,
      listening: false,
      speechText: 'I found a sedan from Chandigarh to Delhi for twenty eight hundred rupees.',
      action: 'none',
    }
  }
  return {
    label: 'DEMO 6/6 · Booking Confirmed',
    emotion: 'HAPPY',
    attention: 'USER_CAMERA',
    speaking: true,
    listening: false,
    speechText: 'Your cab is confirmed! Have a safe and pleasant journey.',
    action: t < 26.8 ? 'double_nod' : 'none',
  }
}

/**
 * V6 Centralized HumanBehaviorDirector coordinating independent layered controllers:
 * - BlinkController (3–7s random blinks + double blinks)
 * - AttentionController (eye-lead ~150ms ahead of head, zero mouse tracking)
 * - VisemeController (multilingual EN/HI/Hinglish Oculus 15-visemes)
 * - Emotional blend layer (partial intensity, never overwrites speech visemes)
 * - Idle breathing (~15 cycles/min), posture variations & cooldown-guarded gestures
 * - Workstation acting (typing + monitor eye sweep, headset adjust, farewell wave)
 */
export class HumanBehaviorDirector {
  public blinks = new BlinkController()
  public attention = new AttentionController()
  public visemes = new VisemeController()

  private rest = new Map<THREE.Object3D, THREE.Euler>()
  private elapsed = 0
  private inactiveSeconds = 0
  private nextIdleGlanceAt = 10.0
  private idleGlanceUntil = 0
  private nextPostureShiftAt = 28.0
  private postureShiftBias = 0
  private nextRareHeadsetAt = 52.0

  private action: HumanAction = 'none'
  private actionElapsed = 0
  private actionDuration = 0
  private actionCooldownUntil = 0

  // Dev Animation Studio controls
  public speed = 1.0
  public paused = false
  public demoActive = false
  private demoElapsed = 0
  private lastDemoSpeech = ''

  public activeViseme: OculusViseme = 'viseme_sil'
  public activeAction: HumanAction = 'none'
  public activeLayers: string[] = []
  public currentDemoLabel = ''

  captureRest(bones: HumanBones) {
    // Relaxed seated posture (eliminates A-pose / T-pose)
    if (bones.leftArm) {
      bones.leftArm.rotation.x = 1.24
      bones.leftArm.rotation.z = 0.16
    }
    if (bones.rightArm) {
      bones.rightArm.rotation.x = 1.24
      bones.rightArm.rotation.z = -0.16
    }
    if (bones.leftForeArm) {
      bones.leftForeArm.rotation.x = -0.45
      bones.leftForeArm.rotation.z = -0.18
    }
    if (bones.rightForeArm) {
      bones.rightForeArm.rotation.x = -0.45
      bones.rightForeArm.rotation.z = 0.18
    }
    for (const b of Object.values(bones)) {
      if (b) this.rest.set(b, b.rotation.clone())
    }
  }

  startDemo() {
    this.demoActive = true
    this.demoElapsed = 0
    this.lastDemoSpeech = ''
  }

  stopDemo() {
    this.demoActive = false
    this.demoElapsed = 0
    this.currentDemoLabel = ''
    this.lastDemoSpeech = ''
    this.visemes.stop()
    this.cancelAction()
  }

  triggerAction(action: HumanAction, durationSec = 1.8, ignoreCooldown = false) {
    if (!ignoreCooldown && this.elapsed < this.actionCooldownUntil && action === this.action) return
    this.action = action
    this.activeAction = action
    this.actionElapsed = 0
    this.actionDuration = Math.max(0.4, durationSec)
    this.actionCooldownUntil = this.elapsed + this.actionDuration + 0.6
  }

  cancelAction() {
    this.action = 'none'
    this.activeAction = 'none'
    this.actionElapsed = 0
  }

  triggerBlink(double = false) {
    this.blinks.trigger(this.elapsed, double)
  }

  startSpeech(text: string) {
    this.visemes.start(text)
  }

  stopSpeech() {
    this.visemes.stop()
    this.activeViseme = 'viseme_sil'
  }

  private setMorph(morphs: MorphMeshEntry[], name: string, target: number, lambda: number, dt: number) {
    for (const entry of morphs) {
      const idx = entry.dict[name]
      if (idx !== undefined) {
        entry.influences[idx] = damp(entry.influences[idx] ?? 0, target, lambda, dt)
      }
    }
  }

  update(
    bones: HumanBones,
    morphs: MorphMeshEntry[],
    opts: {
      emotion: HumanEmotion
      attention: AttentionTarget
      speaking: boolean
      listening: boolean
      audioLevel: number
      dtRaw: number
      audioTimeSec?: number
      audioDurationSec?: number
    },
  ) {
    if (this.paused) return
    const dt = Math.min(0.05, Math.max(0.001, opts.dtRaw * this.speed))
    this.elapsed += dt
    const t = this.elapsed

    let emotion = opts.emotion
    let attTarget = opts.attention
    let speaking = opts.speaking
    let listening = opts.listening
    let audioLevel = opts.audioLevel

    // Override smoothly when running the DEV 30-second simulated demo sequence
    if (this.demoActive) {
      this.demoElapsed += dt
      const stage = sampleDemoSequence(this.demoElapsed)
      if (!stage) {
        this.stopDemo()
      } else {
        this.currentDemoLabel = stage.label
        emotion = stage.emotion
        attTarget = stage.attention
        speaking = stage.speaking
        listening = stage.listening
        audioLevel = speaking ? 0.55 + Math.abs(Math.sin(t * 7.8)) * 0.35 : 0
        if (speaking && stage.speechText && stage.speechText !== this.lastDemoSpeech) {
          this.lastDemoSpeech = stage.speechText
          this.visemes.start(stage.speechText)
        } else if (!speaking && this.lastDemoSpeech) {
          this.lastDemoSpeech = ''
          this.visemes.stop()
        }
        if (stage.action && stage.action !== 'none' && this.action !== stage.action) {
          this.triggerAction(stage.action, stage.action === 'typing' ? 4.8 : 1.4, true)
        }
      }
    } else if (speaking || listening || this.action !== 'none') {
      // Reset inactivity timer during any active conversation/workstation event
      this.inactiveSeconds = 0
      this.postureShiftBias = damp(this.postureShiftBias, 0, 2.5, dt)
    } else if (attTarget === 'USER_CAMERA') {
      // Tiered natural inactivity behaviour (never spams "Are you still there?")
      this.inactiveSeconds += dt
      const idle = this.inactiveSeconds
      if (idle >= 10 && idle < 25) {
        if (t >= this.nextIdleGlanceAt) {
          this.idleGlanceUntil = t + 2.0
          this.nextIdleGlanceAt = t + 9.0 + Math.random() * 6.0
        }
        if (t < this.idleGlanceUntil) attTarget = 'COMPUTER_SCREEN'
      } else if (idle >= 25 && idle < 45) {
        if (t >= this.nextPostureShiftAt) {
          this.postureShiftBias = (Math.random() - 0.5) * 0.032
          this.nextPostureShiftAt = t + 14.0 + Math.random() * 8.0
          this.blinks.trigger(t, false)
        }
      } else if (idle >= 45 && idle < 90) {
        if (t >= this.nextRareHeadsetAt) {
          this.nextRareHeadsetAt = t + 45.0 + Math.random() * 30.0
          this.triggerAction('headset_adjust', 2.0)
        }
      } else if (idle >= 90) {
        // Calm composed waiting posture
        this.postureShiftBias = damp(this.postureShiftBias, 0, 1.5, dt)
      }
    }

    // Advance active one-shot action
    let aEnv = 0
    let aProg = 0
    if (this.action !== 'none') {
      this.actionElapsed += dt
      aProg = Math.min(1, this.actionElapsed / this.actionDuration)
      aEnv = Math.sin(aProg * Math.PI)
      if (this.actionElapsed >= this.actionDuration) {
        this.action = 'none'
        this.activeAction = 'none'
      }
    }

    const layers: string[] = ['breathing', 'blink', 'attention']

    // 1. Natural blinking
    const blinkVal = this.blinks.update(t, dt, attTarget === 'COMPUTER_SCREEN' || attTarget === 'BOOKING_DETAILS')
    this.setMorph(morphs, 'eyeBlinkLeft', blinkVal, 28, dt)
    this.setMorph(morphs, 'eyeBlinkRight', blinkVal, 28, dt)

    // 2. Oculus 15-viseme lip-sync (authoritative audio playback clock when available!)
    const { viseme, weight } = this.visemes.update(
      dt,
      speaking,
      audioLevel,
      opts.audioTimeSec,
      opts.audioDurationSec,
    )
    this.activeViseme = viseme
    if (speaking) layers.push('visemes')
    for (const v of ALL_VISEMES) {
      this.setMorph(morphs, v, v === viseme ? Math.min(1, weight * 0.96) : 0, 20, dt)
    }
    const jawTarget =
      speaking && viseme !== 'viseme_sil' && viseme !== 'viseme_PP' && viseme !== 'viseme_FF'
        ? weight * 0.34
        : 0
    this.setMorph(morphs, 'jawOpen', jawTarget, 18, dt)

    // 3. Weighted emotional expression layer
    layers.push(`emo:${emotion.toLowerCase()}`)
    const em = EMOTION_MORPHS[emotion] || EMOTION_MORPHS.NEUTRAL
    for (const key of EMOTION_KEYS) {
      let target = em[key] ?? 0
      if (speaking && key.startsWith('mouth')) target *= 0.42
      this.setMorph(morphs, key, target, 5.2, dt)
    }

    // 4. Coordinated eye-lead attention
    const reading = this.action === 'typing' && (attTarget === 'COMPUTER_SCREEN' || attTarget === 'MAP_SCREEN')
    this.attention.update(t, dt, attTarget, reading)
    if (bones.leftEye && bones.rightEye) {
      const lr = this.rest.get(bones.leftEye)!
      const rr = this.rest.get(bones.rightEye)!
      bones.leftEye.rotation.y = damp(bones.leftEye.rotation.y, lr.y + this.attention.eyeYaw * 0.72, 16, dt)
      bones.rightEye.rotation.y = damp(bones.rightEye.rotation.y, rr.y + this.attention.eyeYaw * 0.72, 16, dt)
      bones.leftEye.rotation.x = damp(bones.leftEye.rotation.x, lr.x + this.attention.eyePitch * 0.65, 16, dt)
      bones.rightEye.rotation.x = damp(bones.rightEye.rotation.x, rr.x + this.attention.eyePitch * 0.65, 16, dt)
    }

    // 5. Breathing (~15 cycles/min -> 1.57 rad/s), shoulders, neck & head acting
    if (bones.spine1) {
      const r = this.rest.get(bones.spine1)!
      const breathe = Math.sin(t * 1.57) * 0.014
      const lean = listening ? 0.042 : attTarget === 'COMPUTER_SCREEN' || attTarget === 'KEYBOARD' ? 0.032 : 0
      bones.spine1.rotation.x = damp(bones.spine1.rotation.x, r.x + breathe + lean + this.postureShiftBias, 4.0, dt)
    }
    if (bones.leftShoulder && bones.rightShoulder) {
      const ls = this.rest.get(bones.leftShoulder)!
      const rs = this.rest.get(bones.rightShoulder)!
      const sh = Math.sin(t * 1.57) * 0.011
      bones.leftShoulder.rotation.z = ls.z + sh
      bones.rightShoulder.rotation.z = rs.z - sh
    }
    if (bones.neck) {
      const r = this.rest.get(bones.neck)!
      bones.neck.rotation.y = damp(bones.neck.rotation.y, r.y + this.attention.headYaw * 0.35 + Math.sin(t * 0.42) * 0.016, 4.0, dt)
    }
    if (bones.head) {
      const r = this.rest.get(bones.head)!
      let nod = speaking ? Math.sin(t * 3.2) * 0.022 : listening ? Math.sin(t * 1.1) * 0.018 : 0
      let tilt = listening ? 0.035 : emotion === 'CURIOUS' || emotion === 'CONFUSED' ? 0.072 : Math.sin(t * 0.55) * 0.015
      if (this.action === 'nod') nod += Math.sin(aProg * Math.PI) * 0.12
      if (this.action === 'double_nod') nod += Math.sin(aProg * Math.PI * 2) * 0.095
      if (this.action === 'head_tilt') tilt += 0.088 * aEnv
      if (emotion === 'APOLOGETIC') nod += 0.068
      bones.head.rotation.x = damp(bones.head.rotation.x, r.x + this.attention.headPitch * 0.55 + nod, 5.0, dt)
      bones.head.rotation.y = damp(bones.head.rotation.y, r.y + this.attention.headYaw * 0.65, 5.0, dt)
      bones.head.rotation.z = damp(bones.head.rotation.z, r.z + tilt, 4.5, dt)
    }

    // 6. Workstation actions (typing, headset adjust, farewell wave)
    if (this.action !== 'none') layers.push(`act:${this.action}`)
    if (bones.leftArm && bones.rightArm && bones.leftForeArm && bones.rightForeArm) {
      const la = this.rest.get(bones.leftArm)!
      const ra = this.rest.get(bones.rightArm)!
      const lf = this.rest.get(bones.leftForeArm)!
      const rf = this.rest.get(bones.rightForeArm)!

      let lArmX = la.x
      let rArmX = ra.x
      let rArmZ = ra.z
      let lForeX = lf.x
      let rForeX = rf.x

      if (this.action === 'typing') {
        lForeX = lf.x - 0.34 + Math.sin(t * 14) * 0.045 * aEnv
        rForeX = rf.x - 0.34 + Math.cos(t * 16) * 0.045 * aEnv
      } else if (this.action === 'mouse_use') {
        rForeX = rf.x - 0.28 + Math.sin(t * 3.8) * 0.028 * aEnv
        rArmZ = ra.z - 0.08 * aEnv + Math.cos(t * 2.9) * 0.022 * aEnv
      } else if (this.action === 'headset_adjust') {
        rArmX = ra.x - 0.52 * aEnv
        rArmZ = ra.z - 0.44 * aEnv
        rForeX = rf.x - 0.92 * aEnv
      } else if (this.action === 'farewell_wave') {
        rArmX = ra.x - 0.62 * aEnv
        rArmZ = ra.z - 0.52 * aEnv
        rForeX = rf.x - 0.62 * aEnv + Math.sin(t * 10) * 0.14 * aEnv
      }

      bones.leftArm.rotation.x = damp(bones.leftArm.rotation.x, lArmX, 5.0, dt)
      bones.rightArm.rotation.x = damp(bones.rightArm.rotation.x, rArmX, 5.0, dt)
      bones.rightArm.rotation.z = damp(bones.rightArm.rotation.z, rArmZ, 5.0, dt)
      bones.leftForeArm.rotation.x = damp(bones.leftForeArm.rotation.x, lForeX, 7.0, dt)
      bones.rightForeArm.rotation.x = damp(bones.rightForeArm.rotation.x, rForeX, 7.0, dt)
    }

    this.activeLayers = layers
  }
}
