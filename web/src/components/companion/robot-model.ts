import * as THREE from 'three'

export interface RobotRig {
  root: THREE.Group
  body: THREE.Group
  head: THREE.Group
  eyesGroup: THREE.Group
  leftEye: THREE.Mesh
  rightEye: THREE.Mesh
  mouth: THREE.Mesh
  mouthMat: THREE.MeshStandardMaterial
  leftEyeMat: THREE.MeshStandardMaterial
  rightEyeMat: THREE.MeshStandardMaterial
  chestRingMat: THREE.MeshStandardMaterial
  chestCoreMat: THREE.MeshStandardMaterial
  leftArm: THREE.Group
  rightArm: THREE.Group
  leftForearm: THREE.Group
  rightForearm: THREE.Group
  shadow: THREE.Mesh
  shadowMat: THREE.MeshBasicMaterial
  dispose: () => void
}

function makeShadowTexture(): THREE.CanvasTexture {
  const size = 128
  const canvas = document.createElement('canvas')
  canvas.width = size
  canvas.height = size
  const ctx = canvas.getContext('2d')!
  const grad = ctx.createRadialGradient(size / 2, size / 2, 4, size / 2, size / 2, size / 2)
  grad.addColorStop(0, 'rgba(15, 23, 42, 0.34)')
  grad.addColorStop(0.55, 'rgba(15, 118, 110, 0.12)')
  grad.addColorStop(1, 'rgba(15, 23, 42, 0)')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, size, size)
  const tex = new THREE.CanvasTexture(canvas)
  tex.needsUpdate = true
  return tex
}

/** Builds a detailed procedural 3D glossy white ceramic AI companion robot. */
export function buildRobotModel(): RobotRig {
  const geometries: THREE.BufferGeometry[] = []
  const materials: THREE.Material[] = []
  const textures: THREE.Texture[] = []

  const trackGeo = <T extends THREE.BufferGeometry>(g: T): T => {
    geometries.push(g)
    return g
  }
  const trackMat = <T extends THREE.Material>(m: T): T => {
    materials.push(m)
    return m
  }

  // ---- Premium materials ----
  const ceramic = trackMat(
    new THREE.MeshPhysicalMaterial({
      color: 0xf7fafc,
      roughness: 0.16,
      metalness: 0.04,
      clearcoat: 1.0,
      clearcoatRoughness: 0.07,
      reflectivity: 0.9,
    }),
  )
  const darkMetal = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x1e293b,
      roughness: 0.34,
      metalness: 0.72,
    }),
  )
  const headsetMat = trackMat(
    new THREE.MeshPhysicalMaterial({
      color: 0x0f172a,
      roughness: 0.38,
      metalness: 0.45,
      clearcoat: 0.35,
      clearcoatRoughness: 0.3,
    }),
  )
  const visorGlass = trackMat(
    new THREE.MeshPhysicalMaterial({
      color: 0x04131c,
      roughness: 0.05,
      metalness: 0.25,
      clearcoat: 1.0,
      clearcoatRoughness: 0.04,
      reflectivity: 1.0,
    }),
  )
  const leftEyeMat = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x22d3ee,
      emissive: 0x06b6d4,
      emissiveIntensity: 2.2,
      roughness: 0.1,
    }),
  )
  const rightEyeMat = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x22d3ee,
      emissive: 0x06b6d4,
      emissiveIntensity: 2.2,
      roughness: 0.1,
    }),
  )
  const mouthMat = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x22d3ee,
      emissive: 0x06b6d4,
      emissiveIntensity: 1.9,
      roughness: 0.15,
    }),
  )
  const chestRingMat = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x2dd4bf,
      emissive: 0x14b8a6,
      emissiveIntensity: 1.8,
      roughness: 0.15,
    }),
  )
  const chestCoreMat = trackMat(
    new THREE.MeshStandardMaterial({
      color: 0x38bdf8,
      emissive: 0x0ea5e9,
      emissiveIntensity: 1.1,
      roughness: 0.2,
    }),
  )

  const root = new THREE.Group()
  const body = new THREE.Group()
  root.add(body)

  // ---- Tapered aerodynamic ceramic torso (LatheGeometry) ----
  const torsoPts = [
    new THREE.Vector2(0.01, -0.78),
    new THREE.Vector2(0.18, -0.72),
    new THREE.Vector2(0.32, -0.52),
    new THREE.Vector2(0.42, -0.22),
    new THREE.Vector2(0.46, 0.04),
    new THREE.Vector2(0.43, 0.2),
    new THREE.Vector2(0.28, 0.28),
    new THREE.Vector2(0.14, 0.3),
    new THREE.Vector2(0.01, 0.3),
  ]
  const torso = new THREE.Mesh(trackGeo(new THREE.LatheGeometry(torsoPts, 40)), ceramic)
  torso.position.y = -0.22
  body.add(torso)

  // Subtle neck collar
  const collar = new THREE.Mesh(trackGeo(new THREE.CylinderGeometry(0.16, 0.19, 0.09, 32)), darkMetal)
  collar.position.y = 0.09
  body.add(collar)

  // Glowing chest indicator reactor core (positioned cleanly in front of torso)
  const chestBezel = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.125, 0.02, 16, 36)), darkMetal)
  chestBezel.position.set(0, -0.17, 0.44)
  body.add(chestBezel)

  const chestRing = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.095, 0.015, 14, 36)), chestRingMat)
  chestRing.position.set(0, -0.17, 0.452)
  body.add(chestRing)

  const chestCore = new THREE.Mesh(trackGeo(new THREE.CircleGeometry(0.08, 28)), chestCoreMat)
  chestCore.position.set(0, -0.17, 0.448)
  body.add(chestCore)

  // ---- Head group ----
  const head = new THREE.Group()
  head.position.set(0, 0.56, 0)
  body.add(head)

  // Sculpted aerodynamic white ceramic head
  const headMesh = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.56, 48, 36)), ceramic)
  headMesh.scale.set(1.06, 0.94, 0.98)
  head.add(headMesh)

  // Dark glass digital visor face (curved front shield, clearly proud of head sphere)
  const visor = new THREE.Mesh(
    trackGeo(new THREE.SphereGeometry(0.555, 48, 36, Math.PI * 0.24, Math.PI * 0.52, Math.PI * 0.28, Math.PI * 0.44)),
    visorGlass,
  )
  visor.scale.set(1.03, 0.92, 0.97)
  visor.rotation.y = Math.PI
  visor.position.set(0, 0.01, 0.04)
  head.add(visor)

  // Backup flat-curved glossy inner screen so eyes/mouth always sit on deep obsidian glass
  const visorBack = new THREE.Mesh(
    trackGeo(new THREE.SphereGeometry(0.42, 36, 28)),
    visorGlass,
  )
  visorBack.scale.set(0.95, 0.72, 0.34)
  visorBack.position.set(0, 0.01, 0.445)
  head.add(visorBack)

  // Subtle speaker dots on chin
  const dotGeo = trackGeo(new THREE.SphereGeometry(0.012, 10, 10))
  for (let i = -2; i <= 2; i++) {
    const dot = new THREE.Mesh(dotGeo, darkMetal)
    dot.position.set(i * 0.042, -0.34, 0.485 - Math.abs(i) * 0.008)
    head.add(dot)
  }

  // ---- Eyes & digital mouth (proud of dark obsidian glass visor) ----
  const eyesGroup = new THREE.Group()
  eyesGroup.position.set(0, 0.04, 0.595)
  head.add(eyesGroup)

  const eyeGeo = trackGeo(new THREE.CapsuleGeometry(0.062, 0.045, 12, 20))
  const leftEye = new THREE.Mesh(eyeGeo, leftEyeMat)
  leftEye.position.set(-0.155, 0.01, 0)
  leftEye.scale.set(1, 1, 0.45)
  eyesGroup.add(leftEye)

  const rightEye = new THREE.Mesh(eyeGeo, rightEyeMat)
  rightEye.position.set(0.155, 0.01, 0)
  rightEye.scale.set(1, 1, 0.45)
  eyesGroup.add(rightEye)

  // Smiling digital mouth arc
  const mouthGeo = trackGeo(new THREE.TorusGeometry(0.088, 0.017, 12, 28, Math.PI))
  const mouth = new THREE.Mesh(mouthGeo, mouthMat)
  mouth.position.set(0, -0.105, 0.58)
  mouth.rotation.z = Math.PI
  mouth.rotation.x = -0.12
  head.add(mouth)

  // ---- Futuristic headset + boom mic ----
  const band = new THREE.Mesh(trackGeo(new THREE.TorusGeometry(0.585, 0.045, 16, 48, Math.PI * 1.04)), headsetMat)
  band.position.set(0, 0.03, 0)
  band.rotation.z = -0.02
  head.add(band)

  const earGeo = trackGeo(new THREE.CylinderGeometry(0.16, 0.16, 0.11, 28))
  const earRingGeo = trackGeo(new THREE.TorusGeometry(0.12, 0.012, 12, 28))
  const leftEar = new THREE.Mesh(earGeo, headsetMat)
  leftEar.rotation.z = Math.PI / 2
  leftEar.position.set(-0.59, 0.01, 0.02)
  head.add(leftEar)
  const leftEarRing = new THREE.Mesh(earRingGeo, chestRingMat)
  leftEarRing.rotation.y = Math.PI / 2
  leftEarRing.position.set(-0.648, 0.01, 0.02)
  head.add(leftEarRing)

  const rightEar = new THREE.Mesh(earGeo, headsetMat)
  rightEar.rotation.z = Math.PI / 2
  rightEar.position.set(0.59, 0.01, 0.02)
  head.add(rightEar)
  const rightEarRing = new THREE.Mesh(earRingGeo, chestRingMat)
  rightEarRing.rotation.y = Math.PI / 2
  rightEarRing.position.set(0.648, 0.01, 0.02)
  head.add(rightEarRing)

  // Curved boom mic arm
  const micCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.6, -0.05, 0.06),
    new THREE.Vector3(0.56, -0.22, 0.34),
    new THREE.Vector3(0.24, -0.26, 0.56),
  ])
  const micBoom = new THREE.Mesh(trackGeo(new THREE.TubeGeometry(micCurve, 20, 0.016, 10, false)), darkMetal)
  head.add(micBoom)
  const micTip = new THREE.Mesh(trackGeo(new THREE.CapsuleGeometry(0.036, 0.065, 10, 16)), headsetMat)
  micTip.rotation.z = Math.PI / 2.2
  micTip.position.set(0.2, -0.265, 0.57)
  head.add(micTip)

  // ---- Articulated left & right arms ----
  const buildArm = (side: -1 | 1) => {
    const arm = new THREE.Group()
    arm.position.set(side * 0.52, -0.04, 0.02)

    const shoulder = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.088, 18, 16)), darkMetal)
    arm.add(shoulder)

    const upper = new THREE.Mesh(trackGeo(new THREE.CapsuleGeometry(0.072, 0.2, 12, 18)), ceramic)
    upper.position.set(side * 0.02, -0.17, 0)
    upper.rotation.z = side * 0.08
    arm.add(upper)

    const forearm = new THREE.Group()
    forearm.position.set(side * 0.04, -0.32, 0.02)
    arm.add(forearm)

    const elbow = new THREE.Mesh(trackGeo(new THREE.SphereGeometry(0.064, 16, 14)), darkMetal)
    forearm.add(elbow)

    const hand = new THREE.Mesh(trackGeo(new THREE.CapsuleGeometry(0.07, 0.16, 12, 18)), ceramic)
    hand.position.set(0, -0.14, 0.04)
    hand.rotation.x = -0.25
    forearm.add(hand)

    return { arm, forearm }
  }

  const left = buildArm(-1)
  const right = buildArm(1)
  body.add(left.arm)
  body.add(right.arm)

  // ---- Soft dynamic contact shadow underneath ----
  const shadowTex = makeShadowTexture()
  textures.push(shadowTex)
  const shadowMat = trackMat(
    new THREE.MeshBasicMaterial({
      map: shadowTex,
      transparent: true,
      depthWrite: false,
      opacity: 0.85,
    }),
  )
  const shadow = new THREE.Mesh(trackGeo(new THREE.PlaneGeometry(1.5, 1.5)), shadowMat)
  shadow.rotation.x = -Math.PI / 2
  shadow.position.y = -1.16
  root.add(shadow)

  const dispose = () => {
    geometries.forEach((g) => g.dispose())
    materials.forEach((m) => m.dispose())
    textures.forEach((t) => t.dispose())
  }

  return {
    root,
    body,
    head,
    eyesGroup,
    leftEye,
    rightEye,
    mouth,
    mouthMat,
    leftEyeMat,
    rightEyeMat,
    chestRingMat,
    chestCoreMat,
    leftArm: left.arm,
    rightArm: right.arm,
    leftForearm: left.forearm,
    rightForearm: right.forearm,
    shadow,
    shadowMat,
    dispose,
  }
}
