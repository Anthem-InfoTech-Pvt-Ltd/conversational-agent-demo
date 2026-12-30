export type CompanionMood =
  | 'IDLE'
  | 'CURIOUS'
  | 'HAPPY'
  | 'LISTENING'
  | 'THINKING'
  | 'SPEAKING'
  | 'CONFUSED'
  | 'EXCITED'
  | 'SLEEPING'
  | 'WAKING_UP'

export interface CursorState {
  /** Normalized cursor position relative to viewport center: -1 (left/bottom) .. +1 (right/top) */
  x: number
  y: number
  /** Distance from the robot center in pixels */
  distance: number
  /** True when cursor is inside the "curious" radius */
  isNear: boolean
  /** True when user has moved pointer at least once */
  active: boolean
}
