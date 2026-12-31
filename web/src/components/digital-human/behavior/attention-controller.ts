import * as THREE from 'three'
import type { AttentionTarget } from '../types'

const damp = (cur: number, target: number, lambda: number, dt: number) =>
  THREE.MathUtils.lerp(cur, target, 1 - Math.exp(-lambda * dt))

// Virtual workstation targets relative to webcam center (ZERO mouse tracking!).
const GAZE_TARGETS: Record<AttentionTarget, { yaw: number; pitch: number }> = {
  USER_CAMERA: { yaw: 0, pitch: 0 },
  COMPUTER_SCREEN: { yaw: -0.22, pitch: 0.14 },
  LEFT_MONITOR: { yaw: -0.32, pitch: 0.09 },
  RIGHT_MONITOR: { yaw: 0.28, pitch: 0.09 },
  MAP_SCREEN: { yaw: -0.26, pitch: 0.11 },
  BOOKING_DETAILS: { yaw: -0.2, pitch: 0.17 },
  KEYBOARD: { yaw: -0.04, pitch: 0.32 },
}

/**
 * Coordinates eye-lead attention:
 * 1. Eyes move immediately toward the virtual target (plus subtle saccades / screen reading sweeps).
 * 2. Head & neck follow smoothly ~120–180ms later.
 */
export class AttentionController {
  private nextSaccadeAt = 2.8
  private saccadeYaw = 0
  private saccadePitch = 0
  public eyeYaw = 0
  public eyePitch = 0
  public headYaw = 0
  public headPitch = 0

  update(
    elapsed: number,
    dt: number,
    target: AttentionTarget,
    readingScreen: boolean,
  ) {
    const base = GAZE_TARGETS[target] || GAZE_TARGETS.USER_CAMERA

    if (readingScreen) {
      // Natural horizontal eye reading sweep across monitor while searching drivers
      this.saccadeYaw = Math.sin(elapsed * 2.4) * 0.085
      this.saccadePitch = Math.sin(elapsed * 0.9) * 0.025
    } else if (elapsed >= this.nextSaccadeAt) {
      this.saccadeYaw = (Math.random() - 0.5) * 0.048
      this.saccadePitch = (Math.random() - 0.5) * 0.026
      this.nextSaccadeAt = elapsed + 2.4 + Math.random() * 3.2
    }

    const desiredEyeYaw = base.yaw + this.saccadeYaw
    const desiredEyePitch = base.pitch + this.saccadePitch

    // Eyes lead swiftly
    this.eyeYaw = damp(this.eyeYaw, desiredEyeYaw, 15, dt)
    this.eyePitch = damp(this.eyePitch, desiredEyePitch, 15, dt)

    // Head follows ~150ms later with smooth damping
    this.headYaw = damp(this.headYaw, base.yaw, 4.2, dt)
    this.headPitch = damp(this.headPitch, base.pitch, 4.2, dt)
  }
}
