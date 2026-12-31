export type HumanEmotion =
  | 'NEUTRAL'
  | 'FRIENDLY'
  | 'HAPPY'
  | 'CURIOUS'
  | 'THINKING'
  | 'CONFUSED'
  | 'CONCERNED'
  | 'APOLOGETIC'
  | 'CONFIDENT'
  | 'SURPRISED'
  | 'RELIEVED'

export type AttentionTarget =
  | 'USER_CAMERA'
  | 'COMPUTER_SCREEN'
  | 'KEYBOARD'
  | 'BOOKING_DETAILS'
  | 'MAP_SCREEN'
  | 'LEFT_MONITOR'
  | 'RIGHT_MONITOR'

export type HumanAction =
  | 'none'
  | 'nod'
  | 'double_nod'
  | 'head_tilt'
  | 'typing'
  | 'mouse_use'
  | 'headset_adjust'
  | 'farewell_wave'

export type OculusViseme =
  | 'viseme_sil'
  | 'viseme_PP'
  | 'viseme_FF'
  | 'viseme_TH'
  | 'viseme_DD'
  | 'viseme_kk'
  | 'viseme_CH'
  | 'viseme_SS'
  | 'viseme_nn'
  | 'viseme_RR'
  | 'viseme_aa'
  | 'viseme_E'
  | 'viseme_I'
  | 'viseme_O'
  | 'viseme_U'

export interface VisemeStep {
  viseme: OculusViseme
  duration: number // seconds
  weight: number   // 0..1
}

export interface HumanTelemetry {
  fps: number
  emotion: HumanEmotion
  attention: AttentionTarget
  viseme: OculusViseme
  action: HumanAction
  scenario: string
}
