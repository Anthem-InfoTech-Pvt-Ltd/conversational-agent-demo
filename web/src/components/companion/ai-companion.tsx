import { useEffect, useRef, useState } from 'react'
import * as THREE from 'three'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import type { VoiceSessionState } from '@/components/ui/voice-session'
import { cn } from '@/lib/utils'
import { buildEnergyPortal, evaluatePortalTimeline } from './energy-portal'
import { RobotAnimationController } from './robot-animation-controller'
import { buildRobotModel } from './robot-model'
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
  teleportKey = 0,
  onTeleportMidpoint,
  onTeleportComplete,
  onClick,
  className,
}: {
  voiceState?: VoiceSessionState
  variant?: 'floating' | 'inline'
  size?: 'avatar' | 'stage' | 'stage-compact' | 'hero'
  showBubble?: boolean
  teleportKey?: number
  onTeleportMidpoint?: () => void
  onTeleportComplete?: () => void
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

  const onMidpointRef = useRef(onTeleportMidpoint)
  onMidpointRef.current = onTeleportMidpoint
  const onCompleteRef = useRef(onTeleportComplete)
  onCompleteRef.current = onTeleportComplete

  const teleportStartRef = useRef<number | null>(null)
  const midpointFiredRef = useRef(false)
  const lastTeleportKeyRef = useRef(teleportKey)

  useEffect(() => {
    if (teleportKey !== lastTeleportKeyRef.current) {
      lastTeleportKeyRef.current = teleportKey
      const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
      if (reduced) {
        onMidpointRef.current?.()
        onCompleteRef.current?.()
        return
      }
      teleportStartRef.current = performance.now()
      midpointFiredRef.current = false
    }
  }, [teleportKey])

  useEffect(() => {
    if (!webglSupported()) {
      setHasWebgl(false)
      return
    }
    const host = canvasHostRef.current
    if (!host) return

    const width = host.clientWidth || 180
    const height = host.clientHeight || 180
    const lowPower = (navigator.hardwareConcurrency || 4) <= 2 || window.innerWidth < 768

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, lowPower ? 1.5 : 2))
    renderer.setSize(width, height)
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.02
    renderer.setClearColor(0x000000, 0)
    renderer.localClippingEnabled = true
    host.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    const pmrem = new THREE.PMREMGenerator(renderer)
    const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    scene.environment = envTex

    // Safe framing guarantees complete headset + robot + portal visibility with generous margin.
    const camera = new THREE.PerspectiveCamera(34, width / height, 0.1, 20)
    camera.position.set(0, 0.24, 5.25)
    camera.lookAt(0, -0.04, 0)

    const hemi = new THREE.HemisphereLight(0xf0fdfa, 0x334155, 1.15)
    scene.add(hemi)
    const key = new THREE.DirectionalLight(0xffffff, 1.55)
    key.position.set(2.5, 4, 3.5)
    scene.add(key)
    const rim = new THREE.DirectionalLight(0x2dd4bf, 1.1)
    rim.position.set(-3, 2, -2)
    scene.add(rim)

    const rig = buildRobotModel()
    scene.add(rig.root)

    const portal = buildEnergyPortal(lowPower)
    scene.add(portal.group)
    scene.add(portal.light)

    const clipPlanes = [portal.clipPlane]
    rig.body.traverse((obj) => {
      if (obj instanceof THREE.Mesh && obj !== rig.shadow) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material]
        for (const m of mats) {
          m.clippingPlanes = clipPlanes
          m.clipShadows = true
          m.needsUpdate = true
        }
      }
    })

    // Precompile shaders once so first teleport never stutters.
    renderer.compile(scene, camera)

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

    const baseBodyY = rig.body.position.y
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop)
      if (paused) return
      const dt = (now - last) / 1000
      last = now

      // Reset body Y each frame so teleport offset never accumulates!
      rig.body.position.y = baseBodyY
      anim.update(rig, moodRef.current, cursorRef.current, dt, reducedMotion)
      const animatedBodyY = rig.body.position.y

      const start = teleportStartRef.current
      if (start !== null) {
        const elapsed = now - start
        const pState = evaluatePortalTimeline(elapsed)

        if (!midpointFiredRef.current && elapsed >= 1200) {
          midpointFiredRef.current = true
          onMidpointRef.current?.()
        }

        rig.body.position.y = animatedBodyY + pState.robotOffsetY
        if (elapsed >= 450 && elapsed < 1100) {
          rig.head.rotation.x += 0.28 * Math.min(1, (elapsed - 450) / 300)
        }
        rig.shadowMat.opacity = 0.85 * pState.shadowAlpha
        portal.update(now / 1000, pState)

        if (elapsed >= 2400) {
          teleportStartRef.current = null
          rig.body.position.y = animatedBodyY
          rig.shadowMat.opacity = 0.85
          portal.update(now / 1000, evaluatePortalTimeline(9999))
          onCompleteRef.current?.()
        }
      }

      renderer.render(scene, camera)
    }
    raf = requestAnimationFrame(loop)

    return () => {
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVisibility)
      ro.disconnect()
      portal.dispose()
      rig.dispose()
      envTex.dispose()
      pmrem.dispose()
      renderer.dispose()
      if (renderer.domElement.parentNode === host) host.removeChild(renderer.domElement)
    }
  }, [cursorRef])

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
      <button
        type="button"
        onClick={() => {
          setClickPulse((p) => p + 1)
          onClick?.()
        }}
        onPointerEnter={() => setHovered(true)}
        onPointerLeave={() => setHovered(false)}
        aria-label={`AI companion (${mood.toLowerCase()}) — click to interact`}
        className={cn(
          'relative cursor-pointer border-0 bg-transparent p-0 outline-none focus-visible:rounded-2xl focus-visible:ring-2 focus-visible:ring-teal-500/60',
          variant === 'floating'
            ? 'h-[98px] w-[98px] sm:h-[142px] sm:w-[142px]'
            : size === 'avatar'
              ? 'h-12 w-12'
              : size === 'stage-compact'
                ? 'h-[96px] w-[96px] sm:h-[108px] sm:w-[108px]'
                : size === 'hero'
                  ? 'h-[260px] w-[260px] xl:h-[280px] xl:w-[280px]'
                  : 'h-[168px] w-[168px] sm:h-[188px] sm:w-[188px]',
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
