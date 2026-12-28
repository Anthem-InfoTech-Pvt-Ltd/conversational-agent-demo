import * as THREE from 'three'
import type { RobotRig } from './robot-model'
import type { CompanionMood, CursorState } from './types'

const damp = (curr: number, target: number, lambda: number, dt: number) =>
  THREE.MathUtils.lerp(curr, target, 1 - Math.exp(-lambda * dt))

export class RobotAnimationController {
  private elapsed = 0
  private nextBlinkAt = 3.2
  private blinkLeft = 0
  private saccadeX = 0
  private saccadeY = 0
  private nextSaccadeAt = 2.5

  update(
    rig: RobotRig,
    mood: CompanionMood,
    cursor: CursorState,
    dtRaw: number,
    reducedMotion: boolean,
  ) {
    const dt = Math.min(0.05, Math.max(0.001, dtRaw))
    this.elapsed += dt
    const t = this.elapsed

    if (reducedMotion) {
      rig.root.position.y = 0
      return
    }

    // ---- Randomized natural blinking (every 3–7s) ----
    if (t >= this.nextBlinkAt) {
      this.blinkLeft = 0.14
      this.nextBlinkAt = t + 3.0 + Math.random() * 4.0
    }
    let blinkScale = 1
    if (this.blinkLeft > 0) {
      this.blinkLeft -= dt
      const p = Math.max(0, this.blinkLeft / 0.14)
      blinkScale = p > 0.5 ? 0.12 : 1 - (0.5 - p) * 0.4
    }

    // ---- Occasional subtle independent eye saccades ----
    if (t >= this.nextSaccadeAt) {
      this.saccadeX = (Math.random() - 0.5) * 0.035
      this.saccadeY = (Math.random() - 0.5) * 0.025
      this.nextSaccadeAt = t + 2.0 + Math.random() * 3.5
    }

    // ---- Target poses by emotional state ----
    let floatAmp = 0.055
    let floatSpeed = 1.9
    let headPitch = 0
    let headYaw = 0
    let headRoll = Math.sin(t * 0.7) * 0.04
    let bodyLeanX = 0
    let eyeScaleY = 1
    let leftEyeScaleY = 1
    let rightEyeScaleY = 1
    let eyeEmissive = 2.1
    let mouthScaleY = 1
    let mouthScaleX = 1
    let chestPulse = 1.5 + Math.sin(t * 2.5) * 0.4
    let rArmZ = 0.18 + Math.sin(t * 1.4) * 0.04
    let rArmX = Math.sin(t * 1.1) * 0.05
    let rForeZ = 0
    let rForeX = -0.15
    let lArmZ = -0.18 - Math.sin(t * 1.3) * 0.04
    let lArmX = Math.sin(t * 0.9) * 0.05
    let lForeX = -0.15

    switch (mood) {
      case 'CURIOUS':
        headRoll = 0.22
        headPitch = 0.06
        bodyLeanX = 0.1
        eyeScaleY = 1.15
        mouthScaleY = 0.55
        mouthScaleX = 0.65
        break
      case 'HAPPY':
        floatAmp = 0.09
        floatSpeed = 3.2
        headRoll = Math.sin(t * 3.5) * 0.06
        eyeScaleY = 0.78
        eyeEmissive = 2.6
        mouthScaleY = 1.35
        mouthScaleX = 1.15
        // Friendly right-hand wave!
        rArmZ = 2.35
        rArmX = 0.15
        rForeZ = Math.sin(t * 9.5) * 0.35
        rForeX = -0.2
        chestPulse = 2.4 + Math.sin(t * 5) * 0.6
        break
      case 'EXCITED':
        floatAmp = 0.13
        floatSpeed = 5.4
        eyeScaleY = 1.12
        eyeEmissive = 3.2
        mouthScaleY = 1.45
        mouthScaleX = 1.2
        rArmZ = 2.55
        rForeZ = Math.sin(t * 13) * 0.45
        lArmZ = -2.2
        lForeX = -0.3
        chestPulse = 3.2
        break
      case 'LISTENING':
        bodyLeanX = 0.12
        headPitch = -0.05
        headRoll = 0.08
        eyeScaleY = 1.08
        eyeEmissive = 2.7
        mouthScaleY = 0.45
        mouthScaleX = 0.6
        chestPulse = 2.2 + Math.sin(t * 4.5) * 0.7
        rArmZ = 0.35
        rForeX = -0.45
        break
      case 'THINKING':
        headRoll = -0.16
        headPitch = -0.18
        headYaw = Math.sin(t * 0.8) * 0.12
        eyeEmissive = 2.0 + Math.sin(t * 4) * 0.7
        mouthScaleY = 0.25
        mouthScaleX = 0.75
        chestPulse = 2.6 + Math.sin(t * 6.5) * 1.1
        rArmZ = 0.65
        rForeX = -1.25
        break
      case 'SPEAKING':
        floatAmp = 0.075
        floatSpeed = 2.8
        headPitch = Math.sin(t * 5.2) * 0.05
        headRoll = Math.sin(t * 2.4) * 0.07
        eyeEmissive = 2.8
        mouthScaleY = 0.45 + Math.abs(Math.sin(t * 12)) * 1.1
        mouthScaleX = 0.9 + Math.sin(t * 8) * 0.15
        chestPulse = 2.4 + Math.abs(Math.sin(t * 10)) * 1.1
        rArmZ = 0.65 + Math.sin(t * 4.5) * 0.25
        rForeX = -0.65 + Math.sin(t * 6) * 0.2
        lArmZ = -0.5 - Math.sin(t * 3.8) * 0.2
        lForeX = -0.55 + Math.cos(t * 5) * 0.15
        break
      case 'CONFUSED':
        headRoll = 0.28
        headYaw = -0.1
        leftEyeScaleY = 1.18
        rightEyeScaleY = 0.65
        mouthScaleY = 0.3
        mouthScaleX = 0.6
        rArmZ = 1.1
        rForeX = -1.1
        break
      case 'SLEEPING':
        floatAmp = 0.025
        floatSpeed = 0.9
        headPitch = 0.28
        headRoll = 0.06
        eyeScaleY = 0.08
        eyeEmissive = 0.6
        mouthScaleY = 0.2
        mouthScaleX = 0.5
        chestPulse = 0.5 + Math.sin(t * 1.2) * 0.25
        rArmZ = 0.1
        lArmZ = -0.1
        break
      case 'WAKING_UP':
        floatAmp = 0.08
        floatSpeed = 2.5
        headPitch = -0.08
        eyeScaleY = 1.1
        eyeEmissive = 2.8
        rArmZ = 1.8
        lArmZ = -1.8
        break
      default:
        // Subtle autonomous look-around when idle
        headYaw = Math.sin(t * 0.45) * 0.1
        headPitch = Math.sin(t * 0.35) * 0.04
        break
    }

    // ---- Real-time cursor tracking (eyes -> head -> subtle body follow) ----
    if (cursor.active && mood !== 'SLEEPING') {
      const lookX = cursor.x
      const lookY = cursor.y
      headYaw = damp(headYaw, lookX * 0.42, 8, dt)
      headPitch = damp(headPitch, -lookY * 0.24, 8, dt)
      if (cursor.isNear && mood === 'IDLE') {
        headRoll = 0.14
        bodyLeanX = 0.08
        eyeScaleY = 1.1
      }
      const eyeTx = THREE.MathUtils.clamp(lookX * 0.065 + this.saccadeX, -0.075, 0.075)
      const eyeTy = THREE.MathUtils.clamp(lookY * 0.045 + this.saccadeY + 0.03, -0.02, 0.09)
      rig.eyesGroup.position.x = damp(rig.eyesGroup.position.x, eyeTx, 12, dt)
      rig.eyesGroup.position.y = damp(rig.eyesGroup.position.y, eyeTy, 12, dt)
    } else if (mood === 'THINKING') {
      rig.eyesGroup.position.x = damp(rig.eyesGroup.position.x, 0.02, 6, dt)
      rig.eyesGroup.position.y = damp(rig.eyesGroup.position.y, 0.085, 6, dt)
    } else {
      rig.eyesGroup.position.x = damp(rig.eyesGroup.position.x, this.saccadeX, 5, dt)
      rig.eyesGroup.position.y = damp(rig.eyesGroup.position.y, 0.03 + this.saccadeY, 5, dt)
    }

    // ---- Floating & breathing ----
    const bob = Math.sin(t * floatSpeed) * floatAmp
    rig.root.position.y = damp(rig.root.position.y, bob, 8, dt)
    const breathe = 1 + Math.sin(t * 2.1) * 0.015
    rig.body.scale.set(1, breathe, 1)
    rig.body.rotation.x = damp(rig.body.rotation.x, bodyLeanX, 5, dt)
    rig.body.rotation.y = damp(rig.body.rotation.y, headYaw * 0.25, 4, dt)

    // Dynamic contact shadow reacts inversely to float height
    const shadowScale = 1 - bob * 0.9
    rig.shadow.scale.set(shadowScale, shadowScale, 1)
    rig.shadowMat.opacity = Math.max(0.35, 0.85 - bob * 2.2)

    // ---- Head rotations ----
    rig.head.rotation.x = damp(rig.head.rotation.x, headPitch, 6, dt)
    rig.head.rotation.y = damp(rig.head.rotation.y, headYaw, 6, dt)
    rig.head.rotation.z = damp(rig.head.rotation.z, headRoll, 5, dt)

    // ---- Eyes & mouth ----
    const finalL = mood === 'CONFUSED' ? leftEyeScaleY * blinkScale : eyeScaleY * blinkScale
    const finalR = mood === 'CONFUSED' ? rightEyeScaleY * blinkScale : eyeScaleY * blinkScale
    rig.leftEye.scale.y = damp(rig.leftEye.scale.y, finalL, 16, dt)
    rig.rightEye.scale.y = damp(rig.rightEye.scale.y, finalR, 16, dt)
    rig.leftEyeMat.emissiveIntensity = damp(rig.leftEyeMat.emissiveIntensity, eyeEmissive, 8, dt)
    rig.rightEyeMat.emissiveIntensity = damp(rig.rightEyeMat.emissiveIntensity, eyeEmissive, 8, dt)
    rig.mouth.scale.y = damp(rig.mouth.scale.y, mouthScaleY, 14, dt)
    rig.mouth.scale.x = damp(rig.mouth.scale.x, mouthScaleX, 10, dt)
    rig.mouthMat.emissiveIntensity = damp(rig.mouthMat.emissiveIntensity, eyeEmissive * 0.9, 8, dt)

    // ---- Chest core glow ----
    rig.chestRingMat.emissiveIntensity = damp(rig.chestRingMat.emissiveIntensity, chestPulse, 8, dt)
    rig.chestCoreMat.emissiveIntensity = damp(rig.chestCoreMat.emissiveIntensity, chestPulse * 0.65, 8, dt)

    // ---- Articulated arms & forearms ----
    rig.rightArm.rotation.z = damp(rig.rightArm.rotation.z, rArmZ, 7, dt)
    rig.rightArm.rotation.x = damp(rig.rightArm.rotation.x, rArmX, 7, dt)
    rig.rightForearm.rotation.z = damp(rig.rightForearm.rotation.z, rForeZ, 12, dt)
    rig.rightForearm.rotation.x = damp(rig.rightForearm.rotation.x, rForeX, 8, dt)

    rig.leftArm.rotation.z = damp(rig.leftArm.rotation.z, lArmZ, 7, dt)
    rig.leftArm.rotation.x = damp(rig.leftArm.rotation.x, lArmX, 7, dt)
    rig.leftForearm.rotation.x = damp(rig.leftForearm.rotation.x, lForeX, 8, dt)
  }
}
