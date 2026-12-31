import * as THREE from 'three'
import type { AttentionTarget, HumanAction, HumanEmotion, OculusViseme } from './types'
import { ALL_VISEMES, VisemeController } from './viseme-engine'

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

// Virtual workstation gaze targets (in radians relative to webcam center — NO mouse tracking!).
const GAZE_TARGETS: Record<AttentionTarget, { yaw: number; pitch: number }> = {
  USER_CAMERA: { yaw: 0, pitch: 0 },
  COMPUTER_SCREEN: { yaw: -0.22, pitch: 0.14 },
  LEFT_MONITOR: { yaw: -0.32, pitch: 0.08 },
  RIGHT_MONITOR: { yaw: 0.28, pitch: 0.08 },
  MAP_SCREEN: { yaw: -0.26, pitch: 0.11 },
  BOOKING_DETAILS: { yaw: -0.2, pitch: 0.18 },
  KEYBOARD: { yaw: -0.05, pitch: 0.34 },
}

const EMOTION_MORPHS: Record<HumanEmotion, Record<string, number>> = {
  NEUTRAL: { mouthSmileLeft: 0.12, mouthSmileRight: 0.12 },
  FRIENDLY: { mouthSmileLeft: 0.34, mouthSmileRight: 0.34, cheekSquintLeft: 0.18, cheekSquintRight: 0.18, browOuterUpLeft: 0.08, browOuterUpRight: 0.08 },
  HAPPY: { mouthSmileLeft: 0.62, mouthSmileRight: 0.62, cheekSquintLeft: 0.42, cheekSquintRight: 0.42, eyeSquintLeft: 0.22, eyeSquintRight: 0.22, browOuterUpLeft: 0.12, browOuterUpRight: 0.12 },
  CURIOUS: { browOuterUpLeft: 0.28, browOuterUpRight: 0.12, mouthSmileLeft: 0.16, mouthSmileRight: 0.16, eyeWideLeft: 0.12, eyeWideRight: 0.12 },
  THINKING: { browDownLeft: 0.18, browDownRight: 0.18, browInnerUp: 0.14, mouthPressLeft: 0.18, mouthPressRight: 0.18, mouthSmileLeft: 0.04, mouthSmileRight: 0.04 },
  CONFUSED: { browInnerUp: 0.34, browDownLeft: 0.24, browOuterUpRight: 0.28, mouthFrownLeft: 0.12, mouthFrownRight: 0.12 },
  CONCERNED: { browInnerUp: 0.42, eyeSquintLeft: 0.12, eyeSquintRight: 0.12, mouthFrownLeft: 0.18, mouthFrownRight: 0.18 },
  APOLOGETIC: { browInnerUp: 0.48, mouthFrownLeft: 0.24, mouthFrownRight: 0.24, mouthSmileLeft: 0.0, mouthSmileRight: 0.0 },
  CONFIDENT: { mouthSmileLeft: 0.28, mouthSmileRight: 0.28, browOuterUpLeft: 0.1, browOuterUpRight: 0.1 },
  SURPRISED: { browInnerUp: 0.42, browOuterUpLeft: 0.45, browOuterUpRight: 0.45, eyeWideLeft: 0.42, eyeWideRight: 0.42 },
  RELIEVED: { mouthSmileLeft: 0.42, mouthSmileRight: 0.42, cheekSquintLeft: 0.24, cheekSquintRight: 0.24, browInnerUp: 0.08 },
}

const EMOTION_KEYS = [
  'mouthSmileLeft', 'mouthSmileRight', 'cheekSquintLeft', 'cheekSquintRight',
  'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight',
  'browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight',
  'mouthFrownLeft', 'mouthFrownRight', 'mouthPressLeft', 'mouthPressRight',
]

/**
 * Centralized layered DigitalHumanController coordinating:
 * - Natural blinking (3–7s + double blink)
 * - Coordinated eye-lead attention toward virtual workstation targets (NO mouse tracking)
 * - Real multilingual text-to-Oculus-viseme lip-sync synced with Sarvam audio
 * - Smooth weighted ARKit facial emotions (yielding mouth shapes during speech)
 * - Seated breathing, head nods/tilts, typing, headset adjustment & farewell wave
 * - Relaxed arms eliminating A-pose / T-pose completely
 */
export class DigitalHumanController {
  public visemes = new VisemeController()
  private rest = new Map<THREE.Object3D, THREE.Euler>()
  private elapsed = 0

  // Blink controller
  private nextBlinkAt = 2.6
  private blinkTimer = 0
  private blinkDuration = 0.14

  // Eye attention controller (eye-lead ~150ms ahead of head)
  private nextSaccadeAt = 3.2
  private saccadeYaw = 0
  private saccadePitch = 0
  private laggedYaw = 0
  private laggedPitch = 0

  // One-shot contextual action
  private action: HumanAction = 'none'
  private actionElapsed = 0
  private actionDuration = 0

  // Current reported states
  public activeViseme: OculusViseme = 'viseme_sil'
  public activeAction: HumanAction = 'none'

  captureRest(bones: HumanBones) {
    // Relax arms cleanly down into a seated customer-support posture (eliminates A-pose / T-pose!)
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

  triggerAction(action: HumanAction, durationSec = 1.8) {
    this.action = action
    this.activeAction = action
    this.actionElapsed = 0
    this.actionDuration = Math.max(0.4, durationSec)
  }

  cancelAction() {
    this.action = 'none'
    this.activeAction = 'none'
    this.actionElapsed = 0
  }

  triggerBlink(double = false) {
    this.blinkTimer = 0.15
    this.blinkDuration = 0.15
    if (double) this.nextBlinkAt = this.elapsed + 0.3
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
    },
  ) {
    const dt = Math.min(0.05, Math.max(0.001, opts.dtRaw))
    this.elapsed += dt
    const t = this.elapsed
    const { emotion, attention, speaking, listening, audioLevel } = opts

    // Advance one-shot action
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

    // ---- 1. Natural Blinking (random 3–7s + occasional double blink) ----
    if (t >= this.nextBlinkAt) {
      this.blinkDuration = 0.12 + Math.random() * 0.05
      this.blinkTimer = this.blinkDuration
      const dbl = Math.random() > 0.78
      this.nextBlinkAt = dbl ? t + 0.28 : t + 3.0 + Math.random() * 4.0
    }
    if (this.blinkTimer > 0) this.blinkTimer = Math.max(0, this.blinkTimer - dt)
    const blinkVal = this.blinkTimer > this.blinkDuration * 0.35 ? 1 : 0
    this.setMorph(morphs, 'eyeBlinkLeft', blinkVal, 28, dt)
    this.setMorph(morphs, 'eyeBlinkRight', blinkVal, 28, dt)

    // ---- 2. Oculus Viseme Lip-Sync (Priority over emotional mouth shapes!) ----
    const { viseme, weight } = this.visemes.update(dt, speaking, audioLevel)
    this.activeViseme = viseme
    for (const v of ALL_VISEMES) {
      this.setMorph(morphs, v, v === viseme ? weight * 0.85 : 0, 19, dt)
    }
    const jawTarget =
      speaking && viseme !== 'viseme_sil' && viseme !== 'viseme_PP' && viseme !== 'viseme_FF'
        ? weight * 0.26
        : 0
    this.setMorph(morphs, 'jawOpen', jawTarget, 17, dt)

    // ---- 3. Weighted ARKit Facial Expressions (never freeze, never fight visemes!) ----
    const em = EMOTION_MORPHS[emotion] || EMOTION_MORPHS.NEUTRAL
    for (const key of EMOTION_KEYS) {
      let target = em[key] ?? 0
      // Soften emotional mouth stretch while actively speaking so visemes stay crisp & natural
      if (speaking && key.startsWith('mouth')) target *= 0.45
      this.setMorph(morphs, key, target, 5.2, dt)
    }

    // ---- 4. Coordinated Eye-Lead Attention (NO mouse tracking!) ----
    if (t >= this.nextSaccadeAt) {
      this.saccadeYaw = (Math.random() - 0.5) * 0.055
      this.saccadePitch = (Math.random() - 0.5) * 0.032
      this.nextSaccadeAt = t + 2.4 + Math.random() * 3.4
    }
    const att = GAZE_TARGETS[attention] || GAZE_TARGETS.USER_CAMERA
    const eyeYaw = att.yaw + this.saccadeYaw
    const eyePitch = att.pitch + this.saccadePitch
    // Head follows eyes with natural ~150ms lag
    this.laggedYaw = damp(this.laggedYaw, att.yaw, 4.4, dt)
    this.laggedPitch = damp(this.laggedPitch, att.pitch, 4.4, dt)

    if (bones.leftEye && bones.rightEye) {
      const lr = this.rest.get(bones.leftEye)!
      const rr = this.rest.get(bones.rightEye)!
      bones.leftEye.rotation.y = damp(bones.leftEye.rotation.y, lr.y + eyeYaw * 0.72, 16, dt)
      bones.rightEye.rotation.y = damp(bones.rightEye.rotation.y, rr.y + eyeYaw * 0.72, 16, dt)
      bones.leftEye.rotation.x = damp(bones.leftEye.rotation.x, lr.x + eyePitch * 0.65, 16, dt)
      bones.rightEye.rotation.x = damp(bones.rightEye.rotation.x, rr.x + eyePitch * 0.65, 16, dt)
    }

    // ---- 5. Natural Seated Breathing & Head/Neck Acting ----
    if (bones.spine1) {
      const r = this.rest.get(bones.spine1)!
      const breathe = Math.sin(t * 1.45) * 0.015
      const lean = listening ? 0.04 : attention === 'COMPUTER_SCREEN' || attention === 'MAP_SCREEN' ? 0.03 : 0
      bones.spine1.rotation.x = damp(bones.spine1.rotation.x, r.x + breathe + lean, 4.0, dt)
    }
    if (bones.leftShoulder && bones.rightShoulder) {
      const ls = this.rest.get(bones.leftShoulder)!
      const rs = this.rest.get(bones.rightShoulder)!
      const sh = Math.sin(t * 1.45) * 0.012
      bones.leftShoulder.rotation.z = ls.z + sh
      bones.rightShoulder.rotation.z = rs.z - sh
    }
    if (bones.neck) {
      const r = this.rest.get(bones.neck)!
      bones.neck.rotation.y = damp(bones.neck.rotation.y, r.y + this.laggedYaw * 0.35 + Math.sin(t * 0.45) * 0.018, 4.0, dt)
    }
    if (bones.head) {
      const r = this.rest.get(bones.head)!
      let nod = speaking ? Math.sin(t * 3.4) * 0.025 : listening ? Math.sin(t * 1.1) * 0.02 : 0
      let tilt = listening ? 0.038 : emotion === 'CURIOUS' || emotion === 'CONFUSED' ? 0.075 : Math.sin(t * 0.6) * 0.018
      if (this.action === 'nod') nod += Math.sin(aProg * Math.PI) * 0.12
      if (this.action === 'double_nod') nod += Math.sin(aProg * Math.PI * 2) * 0.095
      if (this.action === 'head_tilt') tilt += 0.09 * aEnv
      if (emotion === 'APOLOGETIC') nod += 0.07
      bones.head.rotation.x = damp(bones.head.rotation.x, r.x + this.laggedPitch * 0.55 + nod, 5.0, dt)
      bones.head.rotation.y = damp(bones.head.rotation.y, r.y + this.laggedYaw * 0.65, 5.0, dt)
      bones.head.rotation.z = damp(bones.head.rotation.z, r.z + tilt, 4.5, dt)
    }

    // ---- 6. Workstation Interaction (typing, headset adjust, farewell wave) ----
    if (bones.leftArm && bones.rightArm && bones.leftForeArm && bones.rightForeArm) {
      const la = this.rest.get(bones.leftArm)!
      const ra = this.rest.get(bones.rightArm)!
      const lf = this.rest.get(bones.leftForeArm)!
      const rf = this.rest.get(bones.rightForeArm)!

      let lArmX = la.x
      let rArmX = ra.x
      let lForeX = lf.x
      let rForeX = rf.x
      let rArmZ = ra.z

      if (this.action === 'typing') {
        // Natural subtle seated keyboard typing movement
        lForeX = lf.x - 0.35 + Math.sin(t * 14) * 0.045 * aEnv
        rForeX = rf.x - 0.35 + Math.cos(t * 16) * 0.045 * aEnv
      } else if (this.action === 'headset_adjust') {
        rArmX = ra.x - 0.55 * aEnv
        rArmZ = ra.z - 0.45 * aEnv
        rForeX = rf.x - 0.95 * aEnv
      } else if (this.action === 'farewell_wave') {
        rArmX = ra.x - 0.65 * aEnv
        rArmZ = ra.z - 0.55 * aEnv
        rForeX = rf.x - 0.65 * aEnv + Math.sin(t * 10) * 0.14 * aEnv
      }

      bones.leftArm.rotation.x = damp(bones.leftArm.rotation.x, lArmX, 5.0, dt)
      bones.rightArm.rotation.x = damp(bones.rightArm.rotation.x, rArmX, 5.0, dt)
      bones.rightArm.rotation.z = damp(bones.rightArm.rotation.z, rArmZ, 5.0, dt)
      bones.leftForeArm.rotation.x = damp(bones.leftForeArm.rotation.x, lForeX, 7.0, dt)
      bones.rightForeArm.rotation.x = damp(bones.rightForeArm.rotation.x, rForeX, 7.0, dt)
    }
  }
}
