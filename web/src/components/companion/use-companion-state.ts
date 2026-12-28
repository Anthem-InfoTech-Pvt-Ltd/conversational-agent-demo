import { useEffect, useRef, useState } from 'react'
import type { VoiceSessionState } from '@/components/ui/voice-session'
import type { CompanionMood } from './types'
import { useIdleDetection } from './use-idle-detection'

/** Reusable emotional expression state machine mapped from real voice/chat state + user interactions. */
export function useCompanionState(
  voiceState: VoiceSessionState,
  hovered: boolean,
  clickedPulse: number,
): CompanionMood {
  const isConversing =
    voiceState === 'listening' ||
    voiceState === 'thinking' ||
    voiceState === 'speaking' ||
    voiceState === 'connecting' ||
    voiceState === 'reconnecting'

  const idleStage = useIdleDetection(isConversing || hovered)
  const [transient, setTransient] = useState<CompanionMood | null>(null)
  const prevIdleRef = useRef(idleStage)
  const mountedRef = useRef(false)

  // Welcome wave on initial arrival
  useEffect(() => {
    if (mountedRef.current) return
    mountedRef.current = true
    setTransient('HAPPY')
    const t = window.setTimeout(() => setTransient(null), 2600)
    return () => window.clearTimeout(t)
  }, [])

  // Smooth wake-up when leaving sleep
  useEffect(() => {
    const prev = prevIdleRef.current
    prevIdleRef.current = idleStage
    if (prev === 'sleeping' && idleStage === 'active') {
      setTransient('WAKING_UP')
      const t = window.setTimeout(() => setTransient(null), 1600)
      return () => window.clearTimeout(t)
    }
  }, [idleStage])

  // Excited jump/wave when user clicks the robot
  useEffect(() => {
    if (!clickedPulse) return
    setTransient('EXCITED')
    const t = window.setTimeout(() => setTransient(null), 1500)
    return () => window.clearTimeout(t)
  }, [clickedPulse])

  // Real voice/chatbot events always take highest priority
  if (voiceState === 'listening' || voiceState === 'interrupted') return 'LISTENING'
  if (voiceState === 'thinking' || voiceState === 'connecting' || voiceState === 'reconnecting') return 'THINKING'
  if (voiceState === 'speaking') return 'SPEAKING'
  if (voiceState === 'error') return 'CONFUSED'
  if (voiceState === 'muted') return 'SLEEPING'

  if (transient) return transient
  if (hovered) return 'HAPPY'
  if (idleStage === 'sleeping') return 'SLEEPING'
  if (idleStage === 'curious') return 'CURIOUS'
  return 'IDLE'
}
