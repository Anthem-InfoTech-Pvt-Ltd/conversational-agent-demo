import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import type { VoiceSessionState } from '@/components/ui/voice-session'
import { cn } from '@/lib/utils'
import { RobotAnimationController } from './robot-animation-controller'
import { buildRobotModel } from './robot-model'
import { RobotSpeechBubble } from './robot-speech-bubble'
import { useCompanionState } from './use-companion-state'
import { useCursorTracking } from './use-cursor-tracking'

function webglSupported(): boolean {
  try {
    const c = document.createElement('canvas')
    return Boolean(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl')))
  } catch {
    return false
  }
}

export function AICompanion({
  voiceState = 'idle',
  variant = 'floating',
  size = 'stage',
  showBubble = true,
  onClick,
  className,
}: {
  voiceState?: VoiceSessionState
  /** 'floating' = bottom-right corner companion; 'inline' = centered hero companion inside chat window */
  variant?: 'floating' | 'inline'
  /** Size preset when variant='inline' ('avatar' = 48x48 header, 'stage' = 148-172px voice stage, 'stage-compact' = 96-108px, 'hero' = 240-290px desktop side companion). */
  size?: 'avatar' | 'stage' | 'stage-compact' | 'hero'
  showBubble?: boolean
  onClick?: () => void
  className?: string
}) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasHostRef = useRef<HTMLDivElement>(null)
  const [hovered, setHovered] = useState(false)
  const [clickPulse, setClickPulse] = useState(0)
  const [hasWebgl, setHasWebgl] = useState(true)

  const cursorRef = useCursorTracking(wrapRef)
  const mood = useCompanionState(voiceState, hovered, clickPulse)
  const moodRef = useRef(mood)
  moodRef.current = mood

  useEffect(() => {
    if (!webglSupported()) {
      setHasWebgl(false)
      return
    }
    const host = canvasHostRef.current
    if (!host) return

    const width = host.clientWidth || 160
    const height = host.clientHeight || 160

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(width, height)
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.08
    renderer.setClearColor(0x000000, 0)
    host.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    const pmrem = new THREE.PMREMGenerator(renderer)
    const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    scene.environment = envTex

    const camera = new THREE.PerspectiveCamera(34, width / height, 0.1, 20)
    camera.position.set(0, 0.05, 4.55)
    camera.lookAt(0, -0.02, 0)

    // Soft studio 3-point lighting
    const hemi = new THREE.HemisphereLight(0xf0fdfa, 0x334155, 1.15)
    scene.add(hemi)
    const key = new THREE.DirectionalLight(0xffffff, 1.6)
    key.position.set(2.5, 4, 3.5)
    scene.add(key)
    const rim = new THREE.DirectionalLight(0x2dd4bf, 1.1)
    rim.position.set(-3, 2, -2)
    scene.add(rim)

    const rig = buildRobotModel()
    scene.add(rig.root)

    const anim = new RobotAnimationController()
    const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false

    let raf = 0
    let last = performance.now()
    let paused = document.hidden

    const onVisibility = () => {
      paused = document.hidden
      if (!paused) last = performance.now()
    }
    document.addEventListener('visibilitychange', onVisibility)

    const onResize = () => {
      const w = host.clientWidth || width
      const h = host.clientHeight || height
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      renderer.setSize(w, h)
    }
    const ro = new ResizeObserver(onResize)
    ro.observe(host)

    const loop = (now: number) => {
      raf = requestAnimationFrame(loop)
      if (paused) return
      const dt = (now - last) / 1000
      last = now
      anim.update(rig, moodRef.current, cursorRef.current, dt, reducedMotion)
      renderer.render(scene, camera)
    }
    raf = requestAnimationFrame(loop)

    return () => {
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVisibility)
      ro.disconnect()
      rig.dispose()
      envTex.dispose()
      pmrem.dispose()
      renderer.dispose()
      if (renderer.domElement.parentNode === host) host.removeChild(renderer.domElement)
    }
  }, [cursorRef])

  const handleActivate = () => {
    setClickPulse((p) => p + 1)
    onClick?.()
  }

  return (
    <div
      ref={wrapRef}
      data-companion-mood={mood}
      className={cn(
        variant === 'floating'
          ? 'fixed right-3 bottom-3 z-40 flex flex-col items-end gap-1.5 sm:right-5 sm:bottom-5'
          : 'relative flex flex-col items-center justify-center',
        className,
      )}
    >
      {showBubble && variant === 'floating' && voiceState === 'idle' ? (
        <RobotSpeechBubble visible={true} />
      ) : null}
      <button
        type="button"
        onClick={handleActivate}
        onPointerEnter={() => setHovered(true)}
        onPointerLeave={() => setHovered(false)}
        aria-label={`AI companion (${mood.toLowerCase()}) — click to interact`}
        className={cn(
          'relative cursor-pointer border-0 bg-transparent p-0 outline-none transition-[width,height] duration-300 ease-out focus-visible:rounded-2xl focus-visible:ring-2 focus-visible:ring-teal-500/60',
          variant === 'floating'
            ? 'h-[98px] w-[98px] sm:h-[142px] sm:w-[142px]'
            : size === 'avatar'
              ? 'h-12 w-12'
              : size === 'stage-compact'
                ? 'h-[96px] w-[96px] sm:h-[108px] sm:w-[108px]'
                : size === 'hero'
                  ? 'h-[240px] w-[240px] 2xl:h-[290px] 2xl:w-[290px]'
                  : 'h-[148px] w-[148px] sm:h-[172px] sm:w-[172px]',
        )}
      >
        {hasWebgl ? (
          <div ref={canvasHostRef} className="h-full w-full" />
        ) : (
          <img
            src="/app/ai-bot.png"
            alt="AI Assistant"
            className="h-full w-full object-contain drop-shadow-lg"
          />
        )}
      </button>
    </div>
  )
}
