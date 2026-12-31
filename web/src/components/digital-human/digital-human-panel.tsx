import { useEffect, useRef, useState } from 'react'
import {
  Maximize2Icon,
  MicOffIcon,
  Minimize2Icon,
  SlidersHorizontalIcon,
  XIcon,
} from 'lucide-react'
import * as THREE from 'three'
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { BRAND } from '@/brand'
import type { VoiceSessionState } from '@/components/ui/voice-session'
import { cn } from '@/lib/utils'
import {
  DigitalHumanController,
  type HumanBones,
  type MorphMeshEntry,
} from './digital-human-controller'
import type {
  AttentionTarget,
  HumanAction,
  HumanEmotion,
  HumanTelemetry,
} from './types'

const MODEL_URL = '/models/receptionist.glb'
const OFFICE_BG_URL = '/app/office-bg.jpg'

export interface HumanActionRequest {
  action: HumanAction
  nonce: number
  duration?: number
}

/** Generate a subtle cotton weave bump texture so the white formal shirt looks natural, not flat plastic. */
function createCottonTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas')
  c.width = 128
  c.height = 128
  const ctx = c.getContext('2d')!
  ctx.fillStyle = '#808080'
  ctx.fillRect(0, 0, 128, 128)
  for (let y = 0; y < 128; y += 2) {
    ctx.fillStyle = y % 4 === 0 ? '#8c8c8c' : '#747474'
    ctx.fillRect(0, y, 128, 1)
  }
  for (let x = 0; x < 128; x += 2) {
    ctx.fillStyle = x % 4 === 0 ? 'rgba(255,255,255,0.08)' : 'rgba(0,0,0,0.08)'
    ctx.fillRect(x, 0, 1, 128)
  }
  const tex = new THREE.CanvasTexture(c)
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  tex.repeat.set(10, 10)
  return tex
}

/** Build a matte-black customer support headset attached directly to the Head bone. */
function buildSupportHeadset(): THREE.Group {
  const group = new THREE.Group()
  group.name = 'SupportHeadset'

  const matteBlack = new THREE.MeshStandardMaterial({
    color: 0x1b1e23,
    roughness: 0.48,
    metalness: 0.35,
  })
  const cushion = new THREE.MeshStandardMaterial({
    color: 0x111317,
    roughness: 0.82,
    metalness: 0.08,
  })
  const metalAccent = new THREE.MeshStandardMaterial({
    color: 0x4b5563,
    roughness: 0.32,
    metalness: 0.78,
  })

  // Arch headband curving comfortably over hair without clipping
  const bandCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-0.098, 0.032, 0.0),
    new THREE.Vector3(-0.094, 0.115, -0.005),
    new THREE.Vector3(-0.056, 0.178, -0.006),
    new THREE.Vector3(0.0, 0.194, -0.006),
    new THREE.Vector3(0.056, 0.178, -0.006),
    new THREE.Vector3(0.094, 0.115, -0.005),
    new THREE.Vector3(0.098, 0.032, 0.0),
  ])
  const bandGeo = new THREE.TubeGeometry(bandCurve, 32, 0.0085, 12, false)
  group.add(new THREE.Mesh(bandGeo, matteBlack))

  // Top soft headband pad
  const padCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-0.045, 0.184, -0.006),
    new THREE.Vector3(0.0, 0.191, -0.006),
    new THREE.Vector3(0.045, 0.184, -0.006),
  ])
  group.add(new THREE.Mesh(new THREE.TubeGeometry(padCurve, 16, 0.011, 10, false), cushion))

  // Left & Right ear cups + soft cushions + metallic accent rings
  for (const side of [-1, 1] as const) {
    const cup = new THREE.Group()
    cup.position.set(side * 0.099, 0.025, 0.0)
    const pad = new THREE.Mesh(new THREE.CylinderGeometry(0.033, 0.033, 0.018, 24), cushion)
    pad.rotation.z = Math.PI / 2
    cup.add(pad)

    const shell = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.031, 0.014, 24), matteBlack)
    shell.rotation.z = Math.PI / 2
    shell.position.x = side * 0.011
    cup.add(shell)

    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.02, 0.0022, 8, 24), metalAccent)
    ring.rotation.y = Math.PI / 2
    ring.position.x = side * 0.019
    cup.add(ring)

    group.add(cup)
  }

  // Adjustable microphone boom curving cleanly beside her left cheek toward mouth
  const boomCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.105, 0.018, 0.01),
    new THREE.Vector3(0.102, -0.012, 0.068),
    new THREE.Vector3(0.066, -0.036, 0.118),
    new THREE.Vector3(0.028, -0.044, 0.132),
  ])
  group.add(new THREE.Mesh(new THREE.TubeGeometry(boomCurve, 22, 0.0032, 8, false), matteBlack))

  // Foam mic tip near mouth corner
  const micTip = new THREE.Mesh(new THREE.CapsuleGeometry(0.0065, 0.011, 6, 12), cushion)
  micTip.rotation.z = Math.PI / 2.2
  micTip.position.set(0.024, -0.045, 0.133)
  group.add(micTip)

  return group
}

const PLAYGROUND_EMOTIONS: HumanEmotion[] = [
  'NEUTRAL', 'FRIENDLY', 'HAPPY', 'CURIOUS', 'THINKING',
  'CONFUSED', 'CONCERNED', 'APOLOGETIC', 'CONFIDENT', 'SURPRISED', 'RELIEVED',
]

const PLAYGROUND_ACTIONS: { label: string; action: HumanAction }[] = [
  { label: 'Nod', action: 'nod' },
  { label: 'Double Nod', action: 'double_nod' },
  { label: 'Head Tilt', action: 'head_tilt' },
  { label: 'Typing', action: 'typing' },
  { label: 'Headset', action: 'headset_adjust' },
  { label: 'Wave', action: 'farewell_wave' },
]

function liveStatusText(voiceState: VoiceSessionState, customLabel?: string): string {
  if (customLabel && voiceState !== 'idle') return customLabel
  switch (voiceState) {
    case 'listening':
    case 'interrupted':
      return 'Listening...'
    case 'thinking':
      return 'Checking availability...'
    case 'speaking':
      return 'Speaking...'
    case 'connecting':
    case 'reconnecting':
      return 'Connecting...'
    case 'muted':
      return 'Muted'
    case 'error':
      return 'Connection issue'
    case 'ended':
      return 'Call ended'
    default:
      return 'Ready to assist'
  }
}

export function DigitalHumanPanel({
  voiceState = 'idle',
  statusLabel,
  audioLevel,
  emotion = 'FRIENDLY',
  attention = 'USER_CAMERA',
  actionRequest,
  lastAssistantText = '',
  scenarioLabel = 'READY',
  embedded = false,
  expanded: expandedProp,
  onExpandedChange,
  className,
}: {
  voiceState?: VoiceSessionState
  statusLabel?: string
  audioLevel?: () => number
  emotion?: HumanEmotion
  attention?: AttentionTarget
  actionRequest?: HumanActionRequest | null
  lastAssistantText?: string
  scenarioLabel?: string
  embedded?: boolean
  expanded?: boolean
  onExpandedChange?: (next: boolean) => void
  className?: string
}) {
  const hostRef = useRef<HTMLDivElement>(null)
  const ctrlRef = useRef<DigitalHumanController | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadFailed, setLoadFailed] = useState(false)
  const [bgFailed, setBgFailed] = useState(false)
  const [innerExpanded, setInnerExpanded] = useState(false)
  const expanded = expandedProp ?? innerExpanded
  const setExpanded = (next: boolean) => {
    if (expandedProp === undefined) setInnerExpanded(next)
    onExpandedChange?.(next)
  }

  // Dev-only Human Animation Playground (auto-stripped in production builds)
  const isDev = import.meta.env.DEV
  const [playgroundOpen, setPlaygroundOpen] = useState(false)
  const [overrideEmotion, setOverrideEmotion] = useState<HumanEmotion | null>(null)
  const [telemetry, setTelemetry] = useState<HumanTelemetry>({
    fps: 60,
    emotion,
    attention,
    viseme: 'viseme_sil',
    action: 'none',
    scenario: scenarioLabel,
  })

  const effectiveEmotion = overrideEmotion ?? emotion

  const stateRef = useRef<VoiceSessionState>(voiceState)
  stateRef.current = voiceState
  const audioRef = useRef(audioLevel)
  audioRef.current = audioLevel
  const emotionRef = useRef<HumanEmotion>(effectiveEmotion)
  emotionRef.current = effectiveEmotion
  const attentionRef = useRef<AttentionTarget>(attention)
  attentionRef.current = attention
  const scenarioRef = useRef(scenarioLabel)
  scenarioRef.current = scenarioLabel
  const speechTextRef = useRef(lastAssistantText)
  speechTextRef.current = lastAssistantText
  const playgroundOpenRef = useRef(playgroundOpen)
  playgroundOpenRef.current = playgroundOpen

  // Sync Sarvam AI TTS speech state directly into Oculus viseme controller
  const prevVoiceStateRef = useRef<VoiceSessionState>(voiceState)
  useEffect(() => {
    const ctrl = ctrlRef.current
    const prev = prevVoiceStateRef.current
    prevVoiceStateRef.current = voiceState
    if (!ctrl) return
    if (voiceState === 'speaking' && prev !== 'speaking') {
      ctrl.startSpeech(speechTextRef.current)
    } else if (voiceState !== 'speaking' && prev === 'speaking') {
      ctrl.stopSpeech()
    }
  }, [voiceState, lastAssistantText])

  // Trigger one-shot scenario acting requests (typing, nod, headset adjust, farewell wave)
  useEffect(() => {
    const ctrl = ctrlRef.current
    if (!ctrl || !actionRequest || actionRequest.action === 'none') return
    ctrl.triggerAction(actionRequest.action, actionRequest.duration ?? 1.8)
  }, [actionRequest?.nonce])

  useEffect(() => {
    const host = hostRef.current
    if (!host) return

    const ctrl = new DigitalHumanController()
    ctrlRef.current = ctrl
    const cottonTex = createCottonTexture()

    let disposed = false
    const width = host.clientWidth || 420
    const height = host.clientHeight || 560

    const renderer = new THREE.WebGLRenderer({
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
    })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(width, height)
    renderer.toneMapping = THREE.ACESFilmicToneMapping
    renderer.toneMappingExposure = 1.02
    renderer.outputColorSpace = THREE.SRGBColorSpace
    renderer.setClearColor(0x000000, 0)
    host.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    const pmrem = new THREE.PMREMGenerator(renderer)
    const envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture
    scene.environment = envTex

    // Natural eye-level webcam framing (~50mm portrait lens)
    const camera = new THREE.PerspectiveCamera(26, width / height, 0.1, 20)
    camera.position.set(0, 1.56, 0.96)
    camera.lookAt(0, 1.54, 0)

    // Balanced daylight matching the modern warm office background
    const hemi = new THREE.HemisphereLight(0xfffaf0, 0x7c7870, 0.85)
    scene.add(hemi)
    const key = new THREE.DirectionalLight(0xfff3df, 1.38) // natural window daylight from right
    key.position.set(1.8, 2.0, 1.9)
    scene.add(key)
    const fill = new THREE.DirectionalLight(0xe5eef6, 0.58) // soft neutral fill from left
    fill.position.set(-1.9, 1.5, 1.2)
    scene.add(fill)
    const rim = new THREE.DirectionalLight(0xfef3c7, 0.42) // warm subtle hair separation
    rim.position.set(-0.4, 2.1, -1.5)
    scene.add(rim)

    const morphMeshes: MorphMeshEntry[] = []
    const bones: HumanBones = {
      head: null,
      neck: null,
      spine: null,
      spine1: null,
      spine2: null,
      leftEye: null,
      rightEye: null,
      leftShoulder: null,
      rightShoulder: null,
      leftArm: null,
      rightArm: null,
      leftForeArm: null,
      rightForeArm: null,
    }
    let ready = false

    const loader = new GLTFLoader()
    loader.load(
      MODEL_URL,
      (gltf) => {
        if (disposed) return
        const model = gltf.scene

        model.traverse((obj) => {
          if (obj instanceof THREE.Mesh) {
            obj.frustumCulled = false
            if (obj.morphTargetDictionary && obj.morphTargetInfluences) {
              morphMeshes.push({
                mesh: obj,
                dict: obj.morphTargetDictionary,
                influences: obj.morphTargetInfluences,
              })
            }

            // Upgrade materials WITHOUT changing her identity/face/hair geometry
            const mats = Array.isArray(obj.material) ? obj.material : [obj.material]
            for (const m of mats) {
              if (!(m instanceof THREE.MeshStandardMaterial)) continue
              if (m.name === 'Wolf3D_Outfit_Top') {
                // Replace gaming-style outfit texture with a crisp white formal cotton shirt
                m.map = null
                m.normalMap = null
                m.roughnessMap = null
                m.metalnessMap = null
                m.color = new THREE.Color(0xe8ecf2)
                m.bumpMap = cottonTex
                m.bumpScale = 0.0045
                m.roughness = 0.9
                m.metalness = 0.02
                m.needsUpdate = true
              } else if (m.name === 'Wolf3D_Hair') {
                // Reduce solid plastic glare, add natural dark espresso warmth
                m.roughness = 0.64
                m.metalness = 0.06
                m.envMapIntensity = 0.65
                m.needsUpdate = true
              } else if (m.name === 'Wolf3D_Skin') {
                // Reduce waxy sheen for realistic balanced skin tones
                m.roughness = 0.58
                m.metalness = 0.0
                m.envMapIntensity = 0.55
                m.needsUpdate = true
              } else if (m.name === 'Wolf3D_Glasses') {
                m.roughness = 0.28
                m.metalness = 0.45
                m.needsUpdate = true
              }
            }
          }
          switch (obj.name) {
            case 'Head': bones.head = obj; break
            case 'Neck': bones.neck = obj; break
            case 'Spine': bones.spine = obj; break
            case 'Spine1': bones.spine1 = obj; break
            case 'Spine2': bones.spine2 = obj; break
            case 'LeftEye': bones.leftEye = obj; break
            case 'RightEye': bones.rightEye = obj; break
            case 'LeftShoulder': bones.leftShoulder = obj; break
            case 'RightShoulder': bones.rightShoulder = obj; break
            case 'LeftArm': bones.leftArm = obj; break
            case 'RightArm': bones.rightArm = obj; break
            case 'LeftForeArm': bones.leftForeArm = obj; break
            case 'RightForeArm': bones.rightForeArm = obj; break
          }
        })

        // Attach professional matte-black customer support headset to Head bone
        if (bones.head) {
          const headset = buildSupportHeadset()
          bones.head.add(headset)
        }

        scene.add(model)
        model.updateMatrixWorld(true)

        // Frame upper chest upward with crisp 8–10% headroom above the full headset arch
        if (bones.head) {
          const hp = new THREE.Vector3()
          bones.head.getWorldPosition(hp)
          camera.position.set(hp.x, hp.y + 0.068, hp.z + 1.14)
          camera.lookAt(hp.x, hp.y - 0.01, hp.z)
        }

        ctrl.captureRest(bones)
        ready = true
        setLoading(false)
        setLoadFailed(false)
      },
      undefined,
      () => {
        if (disposed) return
        setLoading(false)
        setLoadFailed(true)
      },
    )

    const onResize = () => {
      const w = host.clientWidth || width
      const h = host.clientHeight || height
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      renderer.setSize(w, h)
    }
    const ro = new ResizeObserver(onResize)
    ro.observe(host)

    let raf = 0
    let last = performance.now()
    let paused = document.hidden
    let frames = 0
    let fpsTimer = 0
    let currentFps = 60

    const onVis = () => {
      paused = document.hidden
      if (!paused) last = performance.now()
    }
    document.addEventListener('visibilitychange', onVis)

    const loop = (now: number) => {
      raf = requestAnimationFrame(loop)
      if (paused) return
      const dtRaw = (now - last) / 1000
      last = now
      const st = stateRef.current
      const lvl = Math.min(1, Math.max(0, audioRef.current ? audioRef.current() : 0))

      frames += 1
      fpsTimer += dtRaw
      if (fpsTimer >= 0.5) {
        currentFps = Math.round(frames / fpsTimer)
        frames = 0
        fpsTimer = 0
        if (isDev && playgroundOpenRef.current) {
          setTelemetry({
            fps: currentFps,
            emotion: emotionRef.current,
            attention: attentionRef.current,
            viseme: ctrl.activeViseme,
            action: ctrl.activeAction,
            scenario: scenarioRef.current,
          })
        }
      }

      if (ready && morphMeshes.length > 0) {
        ctrl.update(bones, morphMeshes, {
          emotion: emotionRef.current,
          attention: attentionRef.current,
          speaking: st === 'speaking',
          listening: st === 'listening' || st === 'interrupted',
          audioLevel: lvl,
          dtRaw,
        })
      }

      renderer.render(scene, camera)
    }
    raf = requestAnimationFrame(loop)

    return () => {
      disposed = true
      ctrlRef.current = null
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVis)
      ro.disconnect()
      cottonTex.dispose()
      envTex.dispose()
      pmrem.dispose()
      renderer.dispose()
      if (renderer.domElement.parentNode === host) host.removeChild(renderer.domElement)
    }
  }, [isDev])

  const statusText = liveStatusText(voiceState, statusLabel)
  const isActiveWave =
    voiceState === 'speaking' ||
    voiceState === 'listening' ||
    voiceState === 'interrupted'

  return (
    <div
      data-slot="digital-human-panel"
      data-embedded={embedded ? 'true' : 'false'}
      className={cn(
        'relative flex flex-col overflow-hidden transition-all duration-300',
        expanded
          ? 'fixed inset-4 z-50 h-auto w-auto rounded-[24px] border border-border/70 shadow-2xl'
          : embedded
            ? 'h-full w-full'
            : 'h-full min-h-[260px] w-full rounded-[22px] border border-stone-300/70 shadow-[0_6px_28px_-8px_rgba(15,23,42,0.18)]',
        className,
      )}
      style={{
        background: 'linear-gradient(160deg, #ede9e0 0%, #e1ded6 48%, #d4d8d4 100%)',
      }}
    >
      {/* Photorealistic warm executive office webcam background */}
      {!bgFailed ? (
        <img
          src={OFFICE_BG_URL}
          alt=""
          aria-hidden="true"
          onError={() => setBgFailed(true)}
          className="pointer-events-none absolute inset-0 h-full w-full object-cover object-center opacity-95"
        />
      ) : null}
      {/* Subtle daylight vignette to integrate character lighting naturally into room */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-gradient-to-t from-slate-950/32 via-transparent to-amber-50/12"
      />

      {/* Top right controls (minimal when embedded; shared header manages identity) */}
      {expanded || !embedded ? (
        <div className="absolute right-3 top-3 z-20 flex items-center gap-1.5">
          {isDev ? (
            <button
              type="button"
              onClick={() => setPlaygroundOpen((v) => !v)}
              aria-label="Toggle animation playground"
              title="Dev Animation Playground"
              className={cn(
                'grid size-8 place-items-center rounded-full border border-white/40 text-white backdrop-blur-md transition',
                playgroundOpen ? 'bg-teal-600/85' : 'bg-slate-900/50 hover:bg-slate-900/70',
              )}
            >
              {playgroundOpen ? <XIcon className="size-3.5" /> : <SlidersHorizontalIcon className="size-3.5" />}
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => setExpanded(!expanded)}
            aria-label={expanded ? 'Exit fullscreen' : 'Expand video'}
            className="grid size-8 place-items-center rounded-full border border-white/40 bg-slate-900/50 text-white backdrop-blur-md transition hover:bg-slate-900/70"
          >
            {expanded ? <Minimize2Icon className="size-4" /> : <Maximize2Icon className="size-4" />}
          </button>
        </div>
      ) : isDev ? (
        <div className="absolute right-3 top-3 z-20">
          <button
            type="button"
            onClick={() => setPlaygroundOpen((v) => !v)}
            aria-label="Toggle animation playground"
            title="Dev Animation Playground"
            className={cn(
              'grid size-7 place-items-center rounded-full border border-white/40 text-white backdrop-blur-md transition',
              playgroundOpen ? 'bg-teal-600/85' : 'bg-slate-900/40 hover:bg-slate-900/65',
            )}
          >
            {playgroundOpen ? <XIcon className="size-3.5" /> : <SlidersHorizontalIcon className="size-3.5" />}
          </button>
        </div>
      ) : null}

      {/* Real-time Three.js GLB WebGL stage */}
      <div ref={hostRef} className="relative z-10 h-full w-full flex-1" />

      {loading ? (
        <div className="pointer-events-none absolute inset-0 z-10 flex flex-col items-center justify-center gap-2 text-xs font-medium text-white drop-shadow">
          <span className="size-5 animate-spin rounded-full border-2 border-teal-300 border-t-transparent" />
          Loading {BRAND.assistantName}…
        </div>
      ) : null}

      {loadFailed ? (
        <div className="pointer-events-none absolute inset-0 z-10 flex flex-col items-center justify-center gap-2 px-4 text-center">
          <img src="/app/ai-bot.png" alt={BRAND.assistantName} className="size-24 object-contain drop-shadow" />
          <span className="text-xs font-medium text-slate-700">3D avatar unavailable</span>
        </div>
      ) : null}

      {/* Dev-only Human Animation Playground (hidden in production) */}
      {isDev && playgroundOpen ? (
        <div className="absolute inset-x-3 bottom-16 z-30 max-h-[58%] overflow-y-auto rounded-xl border border-white/25 bg-slate-950/85 p-2.5 text-[10px] text-slate-100 backdrop-blur-md">
          <div className="mb-1.5 flex items-center justify-between font-semibold text-teal-300">
            <span>Animation Playground (DEV)</span>
            <span className="font-mono text-slate-300">{telemetry.fps} FPS</span>
          </div>
          <div className="mb-2 grid grid-cols-2 gap-x-2 gap-y-0.5 rounded bg-white/5 px-2 py-1 font-mono text-[9.5px] text-slate-300">
            <span>emo: <b className="text-white">{telemetry.emotion}</b></span>
            <span>eye: <b className="text-white">{telemetry.attention}</b></span>
            <span>vis: <b className="text-teal-300">{telemetry.viseme}</b></span>
            <span>act: <b className="text-amber-300">{telemetry.action}</b></span>
            <span className="col-span-2 truncate">scn: <b className="text-cyan-300">{telemetry.scenario}</b></span>
          </div>
          <div className="mb-1 text-[9.5px] font-semibold uppercase tracking-wide text-slate-400">Emotion</div>
          <div className="mb-2 flex flex-wrap gap-1">
            <button
              type="button"
              onClick={() => setOverrideEmotion(null)}
              className={cn(
                'rounded px-1.5 py-0.5 transition',
                overrideEmotion === null ? 'bg-teal-500 text-white' : 'bg-white/10 hover:bg-white/20',
              )}
            >
              Auto
            </button>
            {PLAYGROUND_EMOTIONS.map((em) => (
              <button
                key={em}
                type="button"
                onClick={() => setOverrideEmotion(em)}
                className={cn(
                  'rounded px-1.5 py-0.5 transition',
                  overrideEmotion === em ? 'bg-teal-500 text-white' : 'bg-white/10 hover:bg-white/20',
                )}
              >
                {em}
              </button>
            ))}
          </div>
          <div className="mb-1 text-[9.5px] font-semibold uppercase tracking-wide text-slate-400">Action</div>
          <div className="flex flex-wrap gap-1">
            {PLAYGROUND_ACTIONS.map(({ label, action }) => (
              <button
                key={action}
                type="button"
                onClick={() => ctrlRef.current?.triggerAction(action, 2.0)}
                className="rounded bg-white/10 px-1.5 py-0.5 transition hover:bg-white/20"
              >
                {label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => ctrlRef.current?.triggerBlink(false)}
              className="rounded bg-white/10 px-1.5 py-0.5 transition hover:bg-white/20"
            >
              Blink
            </button>
            <button
              type="button"
              onClick={() => ctrlRef.current?.triggerBlink(true)}
              className="rounded bg-white/10 px-1.5 py-0.5 transition hover:bg-white/20"
            >
              2× Blink
            </button>
          </div>
        </div>
      ) : null}

      {/* Integrated translucent glass Live Status Bar: Aira · AI Receptionist + Activity */}
      <div className="pointer-events-none absolute inset-x-3 bottom-3 z-20 flex items-center justify-between gap-2 rounded-2xl border border-white/25 bg-slate-950/48 px-3.5 py-2 text-white shadow-lg backdrop-blur-md">
        <div className="flex min-w-0 flex-col leading-tight">
          <span className="truncate text-[13px] font-semibold tracking-tight">{BRAND.assistantName}</span>
          <span className="truncate text-[10.5px] text-white/75">{BRAND.assistantRole}</span>
        </div>

        <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-white/12 px-2.5 py-1 text-[11px] font-medium">
          {voiceState === 'muted' ? (
            <MicOffIcon className="size-3 text-slate-300" aria-hidden="true" />
          ) : isActiveWave ? (
            <span className="flex h-3 items-center gap-0.5" aria-hidden="true">
              <span className="h-1.5 w-0.5 animate-pulse rounded-full bg-teal-300" />
              <span className="h-3 w-0.5 animate-pulse rounded-full bg-teal-300 [animation-delay:120ms]" />
              <span className="h-2 w-0.5 animate-pulse rounded-full bg-teal-300 [animation-delay:240ms]" />
              <span className="h-2.5 w-0.5 animate-pulse rounded-full bg-teal-300 [animation-delay:360ms]" />
            </span>
          ) : voiceState === 'thinking' ? (
            <span className="flex items-center gap-1" aria-hidden="true">
              <span className="size-1.5 animate-bounce rounded-full bg-violet-300" />
              <span className="size-1.5 animate-bounce rounded-full bg-violet-300 [animation-delay:120ms]" />
              <span className="size-1.5 animate-bounce rounded-full bg-violet-300 [animation-delay:240ms]" />
            </span>
          ) : (
            <span
              className={cn(
                'size-2 rounded-full',
                voiceState === 'connecting' || voiceState === 'reconnecting'
                  ? 'animate-pulse bg-amber-300'
                  : voiceState === 'error'
                    ? 'bg-rose-400'
                    : voiceState === 'ended'
                      ? 'bg-slate-400'
                      : 'bg-emerald-400',
              )}
            />
          )}
          <span className="whitespace-nowrap">{statusText}</span>
        </span>
      </div>
    </div>
  )
}
