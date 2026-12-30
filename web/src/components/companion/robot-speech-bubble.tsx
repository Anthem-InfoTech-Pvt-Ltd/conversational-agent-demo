import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'

const DEFAULT_LINES = [
  'Hey there! 👋',
  'Need a cab or food?',
  "I'm here if you need me.",
  'Tap me to start talking!',
  'English, Hindi ya Hinglish — bolo!',
]

export function RobotSpeechBubble({
  visible,
  messages = DEFAULT_LINES,
  className,
}: {
  visible: boolean
  messages?: string[]
  className?: string
}) {
  const [idx, setIdx] = useState(0)
  const [shown, setShown] = useState(false)
  const [typed, setTyped] = useState('')

  // Periodic polite speech bubble with cooldowns
  useEffect(() => {
    if (!visible) {
      setShown(false)
      return
    }
    const first = window.setTimeout(() => setShown(true), 2200)
    const cycle = window.setInterval(() => {
      setShown(false)
      window.setTimeout(() => {
        setIdx((i) => (i + 1) % messages.length)
        setShown(true)
      }, 450)
    }, 11_000)
    return () => {
      window.clearTimeout(first)
      window.clearInterval(cycle)
    }
  }, [visible, messages.length])

  // Subtle typing effect
  useEffect(() => {
    if (!shown) return
    const full = messages[idx] ?? ''
    let pos = 0
    setTyped('')
    const id = window.setInterval(() => {
      pos += 1
      setTyped(full.slice(0, pos))
      if (pos >= full.length) window.clearInterval(id)
    }, 32)
    const hide = window.setTimeout(() => setShown(false), 5200)
    return () => {
      window.clearInterval(id)
      window.clearTimeout(hide)
    }
  }, [shown, idx, messages])

  return (
    <div
      aria-live="polite"
      className={cn(
        'pointer-events-none rounded-2xl border border-teal-500/25 bg-background/85 px-3 py-1.5 text-[11.5px] font-medium whitespace-nowrap text-foreground shadow-[0_8px_24px_-8px_rgba(15,118,110,0.3)] backdrop-blur-md transition-all duration-300',
        shown && visible ? 'translate-y-0 scale-100 opacity-100' : 'translate-y-2 scale-95 opacity-0',
        className,
      )}
    >
      {typed || '\u00A0'}
    </div>
  )
}
