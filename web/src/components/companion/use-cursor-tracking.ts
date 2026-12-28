import { useEffect, useRef } from 'react'
import type { CursorState } from './types'

const CURIOUS_RADIUS_PX = 240

/** Tracks mouse/touch coordinates in a ref (zero React re-renders per frame). */
export function useCursorTracking(targetRef: React.RefObject<HTMLElement | null>) {
  const stateRef = useRef<CursorState>({
    x: 0,
    y: 0,
    distance: 9999,
    isNear: false,
    active: false,
  })

  useEffect(() => {
    const updateFromClient = (clientX: number, clientY: number) => {
      const el = targetRef.current
      if (el) {
        const rect = el.getBoundingClientRect()
        const cx = rect.left + rect.width / 2
        const cy = rect.top + rect.height / 2
        const dx = clientX - cx
        const dy = clientY - cy
        const dist = Math.hypot(dx, dy)
        const nx = Math.max(-1, Math.min(1, dx / Math.max(180, window.innerWidth * 0.45)))
        const ny = Math.max(-1, Math.min(1, -dy / Math.max(180, window.innerHeight * 0.45)))
        stateRef.current = { x: nx, y: ny, distance: dist, isNear: dist < CURIOUS_RADIUS_PX, active: true }
      } else {
        const nx = (clientX / Math.max(1, window.innerWidth)) * 2 - 1
        const ny = -((clientY / Math.max(1, window.innerHeight)) * 2 - 1)
        stateRef.current = { x: nx, y: ny, distance: 9999, isNear: false, active: true }
      }
    }

    const onMove = (e: PointerEvent) => updateFromClient(e.clientX, e.clientY)
    const onTouch = (e: TouchEvent) => {
      const t = e.touches[0]
      if (t) updateFromClient(t.clientX, t.clientY)
    }
    const onLeave = () => {
      stateRef.current = { ...stateRef.current, active: false, isNear: false }
    }

    window.addEventListener('pointermove', onMove, { passive: true })
    window.addEventListener('touchstart', onTouch, { passive: true })
    window.addEventListener('touchmove', onTouch, { passive: true })
    document.addEventListener('pointerleave', onLeave)
    return () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('touchstart', onTouch)
      window.removeEventListener('touchmove', onTouch)
      document.removeEventListener('pointerleave', onLeave)
    }
  }, [targetRef])

  return stateRef
}
