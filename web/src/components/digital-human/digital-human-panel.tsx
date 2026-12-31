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
  HumanBehaviorDirector,
  type HumanBones,
  type MorphMeshEntry,
} from './behavior/director'
import type {
  AttentionTarget,
  HumanAction,
  HumanEmotion,
  HumanTelemetry,
} from './types'

const MODEL_URL = '/models/receptionist-v5.glb'
const MODEL_FALLBACK_URL = '/models/receptionist-v4.glb'
const OFFICE_BG_URL = '/app/office-bg.jpg'

export interface HumanActionRequest {
  action: HumanAction
  nonce: number
  duration?: number
}

/** Generate a crisp 512x512 tailored white cotton formal shirt texture with weave, placket, seams & buttons. */
function createFormalShirtTextures(): { map: THREE.CanvasTexture; bump: THREE.CanvasTexture } {
  const c = document.createElement('canvas')
  c.width = 512
  c.height = 512
  const ctx = c.getContext('2d')!

  // Soft tailored ivory-white cotton base (avoids blown-out flat pure white)
  const baseGrad = ctx.createLinearGradient(0, 0, 0, 512)
  baseGrad.addColorStop(0, '#dfe4ec')
  baseGrad.addColorStop(0.28, '#eaeef3')
  baseGrad.addColorStop(1, '#e1e6ee')
  ctx.fillStyle = baseGrad
  ctx.fillRect(0, 0, 512, 512)

  // Fine woven cotton grain
  for (let y = 0; y < 512; y += 2) {
    ctx.fillStyle = y % 4 === 0 ? 'rgba(255,255,255,0.22)' : 'rgba(100,116,139,0.045)'
    ctx.fillRect(0, y, 512, 1)
  }
  for (let x = 0; x < 512; x += 2) {
    ctx.fillStyle = x % 4 === 0 ? 'rgba(255,255,255,0.12)' : 'rgba(71,85,105,0.035)'
    ctx.fillRect(x, 0, 1, 512)
  }

  // Subtle vertical shoulder/drape shadows
  for (const sx of [130, 382]) {
    const fold = ctx.createRadialGradient(sx, 210, 10, sx, 210, 120)
    fold.addColorStop(0, 'rgba(71,85,105,0.07)')
    fold.addColorStop(1, 'rgba(71,85,105,0)')
    ctx.fillStyle = fold
    ctx.fillRect(sx - 120, 60, 240, 360)
  }

  // Center front placket + subtle stitching + matte pearl buttons
  ctx.fillStyle = 'rgba(255,255,255,0.35)'
  ctx.fillRect(244, 0, 24, 512)
  ctx.strokeStyle = 'rgba(100,116,139,0.28)'
  ctx.lineWidth = 1.5
  ctx.setLineDash([4, 3])
  ctx.beginPath()
  ctx.moveTo(246, 0); ctx.lineTo(246, 512)
  ctx.moveTo(266, 0); ctx.lineTo(266, 512)
  ctx.stroke()
  ctx.setLineDash([])

  for (const by of [95, 165, 235, 305, 375]) {
    ctx.fillStyle = 'rgba(71,85,105,0.22)'
    ctx.beginPath()
    ctx.arc(256, by + 2, 5.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = '#f1f5f9'
    ctx.beginPath()
    ctx.arc(256, by, 5, 0, Math.PI * 2)
    ctx.fill()
    ctx.strokeStyle = 'rgba(100,116,139,0.35)'
    ctx.lineWidth = 0.8
    ctx.stroke()
  }

  const map = new THREE.CanvasTexture(c)
  map.colorSpace = THREE.SRGBColorSpace
  map.wrapS = map.wrapT = THREE.RepeatWrapping

  // Matching fine weave bump map
  const b = document.createElement('canvas')
  b.width = 128
  b.height = 128
  const bctx = b.getContext('2d')!
  bctx.fillStyle = '#808080'
  bctx.fillRect(0, 0, 128, 128)
  for (let y = 0; y < 128; y += 2) {
    bctx.fillStyle = y % 4 === 0 ? '#929292' : '#6e6e6e'
    bctx.fillRect(0, y, 128, 1)
  }
  const bump = new THREE.CanvasTexture(b)
  bump.wrapS = bump.wrapT = THREE.RepeatWrapping
  bump.repeat.set(12, 12)
  return { map, bump }
}

/** Generate directional fine hair strand bump texture to reduce flat plastic look. */
function createHairStrandTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas')
  c.width = 128
  c.height = 128
  const ctx = c.getContext('2d')!
  ctx.fillStyle = '#808080'
  ctx.fillRect(0, 0, 128, 128)
  for (let x = 0; x < 128; x += 2) {
    const v = 96 + Math.floor((Math.sin(x * 0.7) * 0.5 + 0.5) * 60)
    ctx.fillStyle = `rgb(${v},${v},${v})`
    ctx.fillRect(x, 0, 1, 128)
  }
  const tex = new THREE.CanvasTexture(c)
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  tex.repeat.set(8, 2)
  return tex
}

/** Subtle 3D tailored formal shirt collar attached to the Neck bone. */
function buildShirtCollar(): THREE.Group {
  const collar = new THREE.Group()
  collar.name = 'FormalShirtCollar'
  const fabric = new THREE.MeshStandardMaterial({
    color: 0xe8ecf2,
    roughness: 0.9,
    metalness: 0.02,
    side: THREE.DoubleSide,
  })
  const innerShadow = new THREE.MeshStandardMaterial({
    color: 0xcbd5e1,
    roughness: 0.95,
    metalness: 0.0,
    side: THREE.DoubleSide,
  })

  // Folded crisp collar band circling the lower neck
  const band = new THREE.Mesh(
    new THREE.CylinderGeometry(0.068, 0.088, 0.042, 28, 1, true, 0.45, Math.PI * 2 - 0.9),
    fabric,
  )
  band.position.set(0, -0.022, -0.008)
  collar.add(band)

  // Left & Right pointed shirt collar lapels resting naturally above collarbone
  for (const side of [-1, 1] as const) {
    const shape = new THREE.Shape()
    shape.moveTo(0, 0)
    shape.lineTo(side * 0.044, 0.012)
    shape.lineTo(side * 0.056, -0.026)
    shape.lineTo(side * 0.012, -0.032)
    shape.closePath()
    const lapel = new THREE.Mesh(new THREE.ShapeGeometry(shape), fabric)
    lapel.position.set(side * 0.014, -0.016, 0.068)
    lapel.rotation.set(0.38, side * 0.24, side * -0.14)
    collar.add(lapel)

    // Subtle shadowed inner edge
    const liner = new THREE.Mesh(new THREE.ShapeGeometry(shape), innerShadow)
    liner.position.set(side * 0.014, -0.018, 0.065)
    liner.rotation.set(0.38, side * 0.24, side * -0.14)
    collar.add(liner)
  }

  return collar
}

/** Build a matte-graphite customer support headset attached directly to the Head bone. */
function buildSupportHeadset(): THREE.Group {
  const group = new THREE.Group()
  group.name = 'SupportHeadset'

  const matteGraphite = new THREE.MeshStandardMaterial({
    color: 0x22262d,
    roughness: 0.44,
    metalness: 0.42,
  })
  const cushion = new THREE.MeshStandardMaterial({
    color: 0x121418,
    roughness: 0.88,
    metalness: 0.06,
  })
  const metalAccent = new THREE.MeshStandardMaterial({
    color: 0x64748b,
    roughness: 0.3,
    metalness: 0.8,
  })

  // Arch headband curving cleanly over hair with generous clearance
  const bandCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-0.10, 0.032, 0.0),
    new THREE.Vector3(-0.095, 0.116, -0.005),
    new THREE.Vector3(-0.056, 0.178, -0.006),
    new THREE.Vector3(0.0, 0.195, -0.006),
    new THREE.Vector3(0.056, 0.178, -0.006),
    new THREE.Vector3(0.095, 0.116, -0.005),
    new THREE.Vector3(0.10, 0.032, 0.0),
  ])
  group.add(new THREE.Mesh(new THREE.TubeGeometry(bandCurve, 32, 0.0085, 12, false), matteGraphite))

  // Top soft headband pad
  const padCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-0.045, 0.185, -0.006),
    new THREE.Vector3(0.0, 0.192, -0.006),
    new THREE.Vector3(0.045, 0.185, -0.006),
  ])
  group.add(new THREE.Mesh(new THREE.TubeGeometry(padCurve, 16, 0.011, 10, false), cushion))

  // Left & Right ear cups + soft cushions + metallic accent rings
  for (const side of [-1, 1] as const) {
    const cup = new THREE.Group()
    cup.position.set(side * 0.101, 0.025, 0.0)
    const pad = new THREE.Mesh(new THREE.CylinderGeometry(0.033, 0.033, 0.018, 24), cushion)
    pad.rotation.z = Math.PI / 2
    cup.add(pad)

    const shell = new THREE.Mesh(new THREE.CylinderGeometry(0.028, 0.031, 0.014, 24), matteGraphite)
    shell.rotation.z = Math.PI / 2
    shell.position.x = side * 0.011
    cup.add(shell)

    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.02, 0.0022, 8, 24), metalAccent)
    ring.rotation.y = Math.PI / 2
    ring.position.x = side * 0.019
    cup.add(ring)

    group.add(cup)
  }

  // Ergonomic microphone boom curving smoothly beside her mouth corner (~2.5cm away)
  const boomCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.106, 0.016, 0.012),
    new THREE.Vector3(0.104, 0.0, 0.068),
    new THREE.Vector3(0.066, -0.008, 0.116),
    new THREE.Vector3(0.036, -0.01, 0.13),
  ])
  group.add(new THREE.Mesh(new THREE.TubeGeometry(boomCurve, 24, 0.003, 8, false), matteGraphite))

  // Compact foam mic capsule positioned accurately beside the corner of her mouth
  const micTip = new THREE.Mesh(new THREE.CapsuleGeometry(0.006, 0.01, 6, 12), cushion)
  micTip.rotation.z = Math.PI / 2.1
  micTip.position.set(0.032, -0.01, 0.132)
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
  { label: 'Mouse', action: 'mouse_use' },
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
  const ctrlRef = useRef<HumanBehaviorDirector | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadFailed, setLoadFailed] = useState(false)
  const [bgFailed, setBgFailed] = useState(false)
  const [innerExpanded, setInnerExpanded] = useState(false)
  const expanded = expandedProp ?? innerExpanded
  const setExpanded = (next: boolean) => {
    if (expandedProp === undefined) setInnerExpanded(next)
    onExpandedChange?.(next)
  }

  // Dev-only Human Animation Studio + Lip-Sync Test Panel state (auto-stripped in production)
  const isDev = import.meta.env.DEV
  const [playgroundOpen, setPlaygroundOpen] = useState(false)
  const [overrideEmotion, setOverrideEmotion] = useState<HumanEmotion | null>(null)
  const [studioPaused, setStudioPaused] = useState(false)
  const [studioSpeed, setStudioSpeed] = useState(1.0)
  const [demoRunning, setDemoRunning] = useState(false)
  const [activeLayers, setActiveLayers] = useState<string[]>([])
  const [demoLabel, setDemoLabel] = useState('')
  const [lipAudioTime, setLipAudioTime] = useState(0)
  const [lipAmp, setLipAmp] = useState(0)
  const [lipWeight, setLipWeight] = useState(0)
  const [lipDrift, setLipDrift] = useState(0)
  const [customAudioMsg, setCustomAudioMsg] = useState('')
  const testAudioRef = useRef<HTMLAudioElement | null>(null)
  const testAnalyserRef = useRef<{ analyser: AnalyserNode; data: Uint8Array<ArrayBuffer> } | null>(null)
  const [testSpeaking, setTestSpeaking] = useState(false)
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
  // Fixes the race condition where voiceState='speaking' arrives 1 frame before lastAssistantText!
  const prevVoiceStateRef = useRef<VoiceSessionState>(voiceState)
  const lastStartedTextRef = useRef<string>('')
  useEffect(() => {
    const ctrl = ctrlRef.current
    const prev = prevVoiceStateRef.current
    prevVoiceStateRef.current = voiceState
    if (!ctrl) return
    if (voiceState === 'speaking') {
      const txt = speechTextRef.current.trim()
      if (prev !== 'speaking' || (txt && txt !== lastStartedTextRef.current)) {
        lastStartedTextRef.current = txt
        ctrl.startSpeech(txt)
      }
    } else if (prev === 'speaking') {
      lastStartedTextRef.current = ''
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

    const ctrl = new HumanBehaviorDirector()
    ctrlRef.current = ctrl
    if (isDev && typeof window !== 'undefined') {
      ;(window as unknown as Record<string, unknown>).__AIRA_DIRECTOR__ = ctrl
    }
    const shirtTex = createFormalShirtTextures()
    const hairTex = createHairStrandTexture()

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
    renderer.toneMappingExposure = 0.96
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

    // Balanced daylight matched directly to the right-side office window
    const hemi = new THREE.HemisphereLight(0xfffaf0, 0x6f6c66, 0.82)
    scene.add(hemi)
    const key = new THREE.DirectionalLight(0xfff1d8, 1.32) // soft window sunlight from right
    key.position.set(2.0, 1.85, 1.7)
    scene.add(key)
    const fill = new THREE.DirectionalLight(0xe4edf6, 0.56) // gentle neutral fill from left
    fill.position.set(-2.0, 1.45, 1.2)
    scene.add(fill)
    const rim = new THREE.DirectionalLight(0xfde68a, 0.44) // warm hair edge separation
    rim.position.set(-0.5, 2.2, -1.6)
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
    const onGltfLoaded = (gltf: { scene: THREE.Group }) => {
      if (disposed) return
      const model = gltf.scene

        let hasEmbeddedHeadset = false
        let hasEmbeddedCollar = false
        model.traverse((obj) => {
          if (obj.name.startsWith('SupportHeadset')) hasEmbeddedHeadset = true
          if (obj.name.startsWith('FormalShirt_Collar')) hasEmbeddedCollar = true
          if (obj instanceof THREE.Mesh) {
            obj.frustumCulled = false
            if (obj.morphTargetDictionary && obj.morphTargetInfluences) {
              morphMeshes.push({
                mesh: obj,
                dict: obj.morphTargetDictionary,
                influences: obj.morphTargetInfluences,
              })
            }

            // Preserve Blender-exported V4 materials (razor-straight blazer, folded shirt collar, ivory cotton, skin micro-normal, hair cards)
            const mats = Array.isArray(obj.material) ? obj.material : [obj.material]
            for (const m of mats) {
              if (!(m instanceof THREE.MeshStandardMaterial)) continue
              if (m.name === 'HairCards_Alpha') {
                m.alphaTest = 0.32
                m.transparent = true
                m.side = THREE.DoubleSide
                m.depthWrite = false
                m.roughness = 0.56
                m.needsUpdate = true
              } else if (m.name.includes('Blazer_Navy')) {
                m.roughness = 0.78
                m.metalness = 0.03
                m.envMapIntensity = 0.55
                m.needsUpdate = true
              } else if (m.name.includes('Shirt_OffWhite') || m.name.includes('Shirt_Ivory') || m.name.includes('Shirt_Collar') || m.name === 'Wolf3D_Outfit_Top' || m.name === 'FormalShirt_Cotton' || m.name === 'InnerShirt_Ivory') {
                m.roughness = 0.88
                m.metalness = 0.02
                m.envMapIntensity = 0.45
                m.needsUpdate = true
              } else if (m.name === 'Wolf3D_Hair') {
                m.bumpMap = hairTex
                m.bumpScale = 0.0065
                m.roughness = 0.54
                m.metalness = 0.08
                m.envMapIntensity = 0.62
                m.needsUpdate = true
              } else if (m.name === 'Wolf3D_Skin') {
                m.roughness = 0.62
                m.metalness = 0.0
                m.envMapIntensity = 0.45
                m.needsUpdate = true
              } else if (m.name.includes('Glasses')) {
                m.roughness = 0.26
                m.metalness = 0.52
                m.envMapIntensity = 0.55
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

        // Disable procedural headset/collar automatically when embedded in receptionist-v2.glb
        if (!hasEmbeddedHeadset && bones.head) {
          bones.head.add(buildSupportHeadset())
        }
        if (!hasEmbeddedCollar && bones.neck) {
          bones.neck.add(buildShirtCollar())
        }

        scene.add(model)
        model.updateMatrixWorld(true)

      // Store Head landmark for dynamic aspect-aware framing on every resize
      headWorld = bones.head ? new THREE.Vector3() : null
      if (bones.head && headWorld) {
        bones.head.getWorldPosition(headWorld)
      }

      // Add subtle stationary dark charcoal ergonomic office chair backrest with woven mesh texture
      if (headWorld && !scene.getObjectByName('OfficeChairBack')) {
        const chairGroup = new THREE.Group()
        chairGroup.name = 'OfficeChairBack'
        const meshMat = new THREE.MeshStandardMaterial({
          color: 0x2a2e36,
          bumpMap: shirtTex.bump,
          bumpScale: 0.008,
          roughness: 0.86,
          metalness: 0.08,
        })
        const frameMat = new THREE.MeshStandardMaterial({
          color: 0x1b1e24,
          roughness: 0.46,
          metalness: 0.35,
        })
        const back = new THREE.Mesh(new THREE.CapsuleGeometry(0.22, 0.24, 10, 24), meshMat)
        back.scale.set(1.06, 1.0, 0.14)
        chairGroup.add(back)
        const rim = new THREE.Mesh(new THREE.TorusGeometry(0.225, 0.014, 10, 32), frameMat)
        rim.scale.set(1.04, 1.48, 0.8)
        chairGroup.add(rim)
        chairGroup.position.set(headWorld.x, headWorld.y - 0.36, headWorld.z - 0.25)
        scene.add(chairGroup)
      }

      frameCamera(host.clientWidth || width, host.clientHeight || height)

      ctrl.captureRest(bones)
      ready = true
      setLoading(false)
      setLoadFailed(false)
    }

    loader.load(
      MODEL_URL,
      onGltfLoaded,
      undefined,
      () => {
        if (disposed) return
        // Graceful fallback to V2 if V3 fails to load
        loader.load(
          MODEL_FALLBACK_URL,
          onGltfLoaded,
          undefined,
          () => {
            if (disposed) return
            setLoading(false)
            setLoadFailed(true)
          },
        )
      },
    )

    let headWorld: THREE.Vector3 | null = null
    const frameCamera = (w: number, h: number) => {
      if (!headWorld) return
      const aspect = Math.max(0.5, w / Math.max(1, h))
      // Dynamic ~18% zoom-out with crisp 8–10% headroom above full headset arch in every viewport
      const distBase = 1.38
      const dist = aspect < 0.72 ? distBase * 1.14 : aspect > 1.35 ? distBase * 0.94 : distBase
      camera.position.set(headWorld.x, headWorld.y + 0.065, headWorld.z + dist)
      camera.lookAt(headWorld.x, headWorld.y - 0.025, headWorld.z)
    }

    const onResize = () => {
      const w = host.clientWidth || width
      const h = host.clientHeight || height
      camera.aspect = w / h
      camera.updateProjectionMatrix()
      frameCamera(w, h)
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
      let lvl = Math.min(1, Math.max(0, audioRef.current ? audioRef.current() : 0))
      const ta = testAudioRef.current
      const taActive = Boolean(ta && !ta.paused && !ta.ended)
      if (taActive && testAnalyserRef.current) {
        const { analyser, data } = testAnalyserRef.current
        analyser.getByteTimeDomainData(data)
        let sum = 0
        for (let i = 0; i < data.length; i++) {
          const v = (data[i] - 128) / 128
          sum += v * v
        }
        lvl = Math.min(1, Math.sqrt(sum / data.length) * 3.8)
      }

      frames += 1
      fpsTimer += dtRaw
      if (fpsTimer >= 0.5) {
        currentFps = Math.round(frames / fpsTimer)
        frames = 0
        fpsTimer = 0
        if (isDev && playgroundOpenRef.current) {
          setActiveLayers(ctrl.activeLayers)
          setDemoLabel(ctrl.currentDemoLabel)
          setDemoRunning(ctrl.demoActive)
          setLipAudioTime(taActive && ta ? Number(ta.currentTime.toFixed(2)) : 0)
          setLipAmp(Number(lvl.toFixed(2)))
          setLipWeight(Number(ctrl.visemes.currentWeight.toFixed(2)))
          setLipDrift(ctrl.visemes.lastDriftMs)
          setTelemetry({
            fps: currentFps,
            emotion: emotionRef.current,
            attention: attentionRef.current,
            viseme: ctrl.activeViseme,
            action: ctrl.activeAction,
            scenario: ctrl.currentDemoLabel || scenarioRef.current,
          })
        }
      }

      if (ready && morphMeshes.length > 0) {
        ctrl.update(bones, morphMeshes, {
          emotion: emotionRef.current,
          attention: attentionRef.current,
          speaking: st === 'speaking' || taActive,
          listening: st === 'listening' || st === 'interrupted',
          audioLevel: lvl,
          dtRaw,
          audioTimeSec: taActive && ta ? ta.currentTime : undefined,
          audioDurationSec: taActive && ta && Number.isFinite(ta.duration) ? ta.duration : undefined,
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
      shirtTex.map.dispose()
      shirtTex.bump.dispose()
      hairTex.dispose()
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
          className="pointer-events-none absolute inset-0 h-full w-full scale-[1.03] object-cover object-center opacity-95 blur-[1.4px]"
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
            <span>Aira Animation Studio (DEV)</span>
            <span className="font-mono text-slate-300">{telemetry.fps} FPS</span>
          </div>
          <div className="mb-2 flex flex-wrap items-center gap-1">
            <button
              type="button"
              onClick={() => {
                const c = ctrlRef.current
                if (!c) return
                if (c.demoActive) {
                  c.stopDemo()
                  setDemoRunning(false)
                } else {
                  c.startDemo()
                  setDemoRunning(true)
                }
              }}
              className={cn(
                'rounded px-2 py-0.5 font-semibold transition',
                demoRunning ? 'bg-rose-500 text-white' : 'bg-teal-500 text-white hover:bg-teal-400',
              )}
            >
              {demoRunning ? 'Stop 30s Demo' : 'Run 30s Demo'}
            </button>
            <button
              type="button"
              onClick={() => {
                const c = ctrlRef.current
                if (!c) return
                c.paused = !c.paused
                setStudioPaused(c.paused)
              }}
              className="rounded bg-white/10 px-2 py-0.5 transition hover:bg-white/20"
            >
              {studioPaused ? 'Resume' : 'Pause'}
            </button>
            <label className="ml-auto inline-flex items-center gap-1 text-[9px] text-slate-300">
              <span>{studioSpeed.toFixed(1)}×</span>
              <input
                type="range"
                min={0.5}
                max={2}
                step={0.1}
                value={studioSpeed}
                onChange={(e) => {
                  const v = Number(e.target.value)
                  setStudioSpeed(v)
                  if (ctrlRef.current) ctrlRef.current.speed = v
                }}
                className="w-16 accent-teal-400"
              />
            </label>
          </div>
          {demoLabel ? (
            <div className="mb-1.5 rounded bg-teal-500/20 px-2 py-0.5 text-[9.5px] font-medium text-teal-200">
              {demoLabel}
            </div>
          ) : null}
          <div className="mb-2 grid grid-cols-2 gap-x-2 gap-y-0.5 rounded bg-white/5 px-2 py-1 font-mono text-[9.5px] text-slate-300">
            <span>emo: <b className="text-white">{telemetry.emotion}</b></span>
            <span>eye: <b className="text-white">{telemetry.attention}</b></span>
            <span>vis: <b className="text-teal-300">{telemetry.viseme}</b></span>
            <span>act: <b className="text-amber-300">{telemetry.action}</b></span>
            <span>t: <b className="text-white">{lipAudioTime}s</b></span>
            <span>amp: <b className="text-emerald-300">{lipAmp}</b></span>
            <span>wt: <b className="text-teal-200">{lipWeight}</b></span>
            <span>drift: <b className="text-amber-200">{lipDrift}ms</b></span>
            <span className="col-span-2 truncate">layers: <b className="text-cyan-300">{activeLayers.join(', ') || 'idle'}</b></span>
          </div>
          <div className="mb-1 text-[9.5px] font-semibold uppercase tracking-wide text-slate-400">Lip-Sync Audio Upload</div>
          <div className="mb-2 flex flex-col gap-1">
            <input
              type="text"
              placeholder="Transcript for uploaded audio…"
              value={customAudioMsg}
              onChange={(e) => setCustomAudioMsg(e.target.value)}
              className="rounded bg-white/10 px-2 py-1 text-[9.5px] text-white placeholder:text-slate-400 focus:outline-none"
            />
            <div className="flex items-center gap-1">
              <input
                type="file"
                accept="audio/*"
                className="w-full text-[9px] text-slate-300 file:mr-2 file:rounded file:border-0 file:bg-teal-600 file:px-2 file:py-0.5 file:text-[9px] file:text-white"
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (!file || !ctrlRef.current) return
                  const url = URL.createObjectURL(file)
                  const audio = new Audio(url)
                  const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
                  const ctx = new AudioCtx()
                  const src = ctx.createMediaElementSource(audio)
                  const analyser = ctx.createAnalyser()
                  analyser.fftSize = 256
                  src.connect(analyser)
                  analyser.connect(ctx.destination)
                  testAnalyserRef.current = { analyser, data: new Uint8Array(analyser.frequencyBinCount) }
                  testAudioRef.current = audio
                  ctrlRef.current.startSpeech(customAudioMsg || 'Hello, I am Aira. How can I help you today?')
                  setTestSpeaking(true)
                  audio.onended = () => {
                    ctrlRef.current?.stopSpeech()
                    setTestSpeaking(false)
                    URL.revokeObjectURL(url)
                    ctx.close()
                  }
                  void audio.play()
                }}
              />
              {testSpeaking ? (
                <button
                  type="button"
                  onClick={() => {
                    testAudioRef.current?.pause()
                    ctrlRef.current?.stopSpeech()
                    setTestSpeaking(false)
                  }}
                  className="shrink-0 rounded bg-rose-500 px-2 py-0.5 text-[9px] font-semibold text-white"
                >
                  Stop
                </button>
              ) : null}
            </div>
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
