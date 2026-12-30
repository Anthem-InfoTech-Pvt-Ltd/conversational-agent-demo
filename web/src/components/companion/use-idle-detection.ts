import { useEffect, useState } from 'react'

export type IdleStage = 'active' | 'curious' | 'sleeping'

/** Detects inactivity (curious look-around at 20s, sleepy at 60s) and wakes on activity. */
export function useIdleDetection(activeOverride = false): IdleStage {
  const [stage, setStage] = useState<IdleStage>('active')

  useEffect(() => {
    if (activeOverride) {
      setStage('active')
      return
    }
    let curiousTimer: number | null = null
    let sleepTimer: number | null = null

    const clearAll = () => {
      if (curiousTimer !== null) window.clearTimeout(curiousTimer)
      if (sleepTimer !== null) window.clearTimeout(sleepTimer)
    }

    const reset = () => {
      clearAll()
      setStage((prev) => (prev === 'active' ? prev : 'active'))
      curiousTimer = window.setTimeout(() => setStage('curious'), 20_000)
      sleepTimer = window.setTimeout(() => setStage('sleeping'), 60_000)
    }

    reset()
    const events = ['pointermove', 'pointerdown', 'keydown', 'scroll', 'touchstart'] as const
    events.forEach((ev) => window.addEventListener(ev, reset, { passive: true }))
    return () => {
      clearAll()
      events.forEach((ev) => window.removeEventListener(ev, reset))
    }
  }, [activeOverride])

  return stage
}
