import * as THREE from 'three'

export interface PortalState {
  open: number
  intensity: number
  flowDir: number
  robotOffsetY: number
  cutGlow: number
  shadowAlpha: number
  active: boolean
}

const PORTAL_Y = -1.06

const NOISE_GLSL = /* glsl */ `
float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float vnoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(
    mix(hash21(i + vec2(0.0, 0.0)), hash21(i + vec2(1.0, 0.0)), u.x),
    mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), u.x),
    u.y
  );
}

float fbm(vec2 p) {
  float v = 0.0;
  float a = 0.5;
  mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
  for (int i = 0; i < 4; i++) {
    v += a * vnoise(p);
    p = rot * p * 2.04 + vec2(1.7, 9.2);
    a *= 0.5;
  }
  return v;
}
`

const PORTAL_VERT = /* glsl */ `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`

const PORTAL_FRAG = /* glsl */ `
uniform float uTime;
uniform float uOpen;
uniform float uIntensity;
uniform float uCutGlow;
varying vec2 vUv;

${NOISE_GLSL}

void main() {
  if (uOpen <= 0.002 && uIntensity <= 0.002) discard;

  vec2 p = (vUv - 0.5) * 2.0;
  float r = length(p);
  float angle = atan(p.y, p.x);

  float warp = fbm(vec2(cos(angle) * 2.5 + uTime * 1.05, sin(angle) * 2.5 - uTime * 0.85)) - 0.5;
  float warpedR = r + warp * 0.08 * uOpen;

  float openR = max(0.07, uOpen * 0.72);
  float innerMask = smoothstep(openR + 0.06, openR - 0.12, warpedR);

  float swirlA = angle + (1.0 / (r + 0.18)) * 1.65 - uTime * 3.1;
  float swirlB = angle - (1.0 / (r + 0.26)) * 1.15 + uTime * 1.9;
  float nA = fbm(vec2(cos(swirlA) * 2.1 + r * 4.0, sin(swirlA) * 2.1 - uTime * 1.7));
  float nB = fbm(vec2(cos(swirlB) * 3.0 - r * 4.5, sin(swirlB) * 3.0 + uTime * 1.4));
  float spiral = smoothstep(0.24, 0.82, nA * 0.62 + nB * 0.48);
  float depth = smoothstep(0.0, openR * 0.96, r);

  vec3 abyssCol   = vec3(0.01, 0.06, 0.10);
  vec3 deepTeal   = vec3(0.02, 0.36, 0.45);
  vec3 turquoise  = vec3(0.06, 0.74, 0.82);
  vec3 cyanBright = vec3(0.22, 0.93, 0.98);
  vec3 whiteHot   = vec3(0.95, 1.0, 1.0);

  vec3 vortexCol = mix(abyssCol, deepTeal, spiral * (0.35 + 0.65 * depth));
  vortexCol = mix(vortexCol, turquoise, pow(spiral, 1.9) * depth * 0.95);
  vortexCol = mix(vortexCol, cyanBright, pow(spiral, 3.2) * depth * 0.8);

  float ringDist = abs(warpedR - openR);
  float plasmaNoise = fbm(vec2(cos(angle) * 3.6 - uTime * 1.6, sin(angle) * 3.6 + uTime * 1.9));
  float plasmaPulse = 0.55 + 0.85 * plasmaNoise;
  float outerBand = exp(-pow(ringDist / 0.12, 2.0)) * plasmaPulse;
  float whiteRim  = exp(-pow(ringDist / 0.032, 2.0)) * (0.75 + 0.5 * plasmaNoise);
  float aura = exp(-pow(max(0.0, warpedR - openR) / 0.24, 2.0)) * 0.42 * uOpen;

  vec3 col = vortexCol;
  float a = innerMask * smoothstep(0.02, 0.22, uOpen) * 0.95;

  vec3 ringCol = mix(deepTeal, turquoise, smoothstep(0.0, 0.5, outerBand));
  ringCol = mix(ringCol, cyanBright, smoothstep(0.35, 0.85, outerBand));
  ringCol = mix(ringCol, whiteHot, clamp(whiteRim * 0.88, 0.0, 1.0));

  col = mix(col, ringCol, clamp(outerBand * 0.92 + whiteRim * 0.85, 0.0, 1.0));
  a = max(a, clamp(outerBand * 0.95 * uOpen + whiteRim * uOpen + aura, 0.0, 1.0));

  float cutDist = abs(warpedR - openR * 0.58);
  float cutBand = exp(-pow(cutDist / 0.042, 2.0)) * uCutGlow;
  col = mix(col, mix(cyanBright, whiteHot, 0.72), clamp(cutBand * 0.95, 0.0, 1.0));
  a = max(a, cutBand * 0.9);

  a *= smoothstep(1.0, 0.76, r);
  gl_FragColor = vec4(col, a);
}
`

const PLASMA_COLLAR_FRAG = /* glsl */ `
uniform float uTime;
uniform float uOpen;
uniform float uIntensity;
varying vec2 vUv;

${NOISE_GLSL}

void main() {
  if (uOpen <= 0.05) discard;
  float flow = fbm(vec2(vUv.x * 10.0 - uTime * 2.2, vUv.y * 3.0 + uTime * 1.1));
  float streaks = smoothstep(0.32, 0.86, flow);
  float tube = sin(vUv.y * 3.14159);
  float alpha = pow(tube, 1.35) * (0.28 + 0.72 * streaks) * uOpen * uIntensity * 0.88;
  vec3 col = mix(vec3(0.05, 0.68, 0.78), vec3(0.88, 0.99, 1.0), pow(streaks, 1.8));
  gl_FragColor = vec4(col, alpha);
}
`

const PARTICLE_VERT = /* glsl */ `
attribute float aAngle;
attribute float aRadius;
attribute float aSpeed;
attribute float aPhase;
attribute float aSize;

uniform float uTime;
uniform float uIntensity;
uniform float uFlowDir;
uniform float uPixelRatio;

varying float vLife;
varying float vHue;

void main() {
  float cycle = fract(aPhase + uTime * aSpeed);
  float r;
  float y;
  float angle = aAngle + uTime * (1.5 + aSpeed * 2.1) + (1.0 - cycle) * 1.9;

  if (uFlowDir < 0.0) {
    r = mix(aRadius * 1.48, 0.05, cycle);
    y = mix(0.95 * (1.0 - cycle * cycle), 0.0, cycle);
    vLife = sin(cycle * 3.14159);
  } else {
    r = mix(0.20, aRadius * 1.36, cycle * 0.88);
    y = cycle * (1.28 + aSize * 0.35);
    vLife = (1.0 - cycle) * smoothstep(0.0, 0.14, cycle);
  }

  vec3 pos = vec3(cos(angle) * r, y, sin(angle) * r);
  vec4 mv = modelViewMatrix * vec4(pos, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = aSize * uPixelRatio * (30.0 / max(1.2, -mv.z)) * (0.45 + 0.55 * uIntensity);
  vHue = fract(aPhase * 3.17);
}
`

const PARTICLE_FRAG = /* glsl */ `
uniform float uIntensity;
varying float vLife;
varying float vHue;

void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float glow = smoothstep(1.0, 0.0, d);
  glow = pow(glow, 1.55);
  vec3 c1 = vec3(0.02, 0.62, 0.74);
  vec3 c2 = vec3(0.55, 0.97, 1.0);
  vec3 col = mix(c1, c2, smoothstep(0.25, 0.9, glow) * 0.75 + vHue * 0.15);
  float alpha = glow * vLife * uIntensity;
  if (alpha < 0.015) discard;
  gl_FragColor = vec4(col, alpha);
}
`

const easeOutCubic = (t: number) => 1 - (1 - t) ** 3
const easeInCubic = (t: number) => t * t * t
const easeInOutQuad = (t: number) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2)

export function evaluatePortalTimeline(elapsedMs: number): PortalState {
  if (elapsedMs < 300) {
    const p = easeOutCubic(elapsedMs / 300)
    return { open: p * 0.30, intensity: p * 0.9, flowDir: -1, robotOffsetY: 0.05 * Math.sin(p * Math.PI), cutGlow: 0, shadowAlpha: 1 - p * 0.4, active: true }
  }
  if (elapsedMs < 600) {
    const p = easeOutCubic((elapsedMs - 300) / 300)
    return { open: 0.30 + p * 0.70, intensity: 0.9 + p * 0.1, flowDir: -1, robotOffsetY: 0, cutGlow: p * 0.3, shadowAlpha: 0.6 - p * 0.5, active: true }
  }
  if (elapsedMs < 1100) {
    const p = easeInCubic((elapsedMs - 600) / 500)
    return { open: 1, intensity: 1, flowDir: -1, robotOffsetY: -p * 2.55, cutGlow: Math.sin(p * Math.PI), shadowAlpha: 0.1 * (1 - p), active: true }
  }
  if (elapsedMs < 1300) {
    const p = easeInOutQuad((elapsedMs - 1100) / 200)
    return { open: 1 - p, intensity: 1 - p * 0.6, flowDir: -1, robotOffsetY: -2.6, cutGlow: 0, shadowAlpha: 0, active: true }
  }
  if (elapsedMs < 1600) {
    const p = easeOutCubic((elapsedMs - 1300) / 300)
    return { open: p, intensity: 0.4 + p * 0.6, flowDir: 1, robotOffsetY: -2.55, cutGlow: p * 0.35, shadowAlpha: 0, active: true }
  }
  if (elapsedMs < 2100) {
    const raw = (elapsedMs - 1600) / 500
    const eased = easeOutCubic(raw)
    const spring = raw > 0.7 ? Math.sin(((raw - 0.7) / 0.3) * Math.PI) * 0.08 : 0
    return { open: 1, intensity: 1, flowDir: 1, robotOffsetY: -2.55 * (1 - eased) + spring, cutGlow: Math.sin(raw * Math.PI), shadowAlpha: raw * 0.28, active: true }
  }
  if (elapsedMs < 2400) {
    const p = easeInOutQuad((elapsedMs - 2100) / 300)
    return { open: 1 - p, intensity: 1 - p, flowDir: 1, robotOffsetY: 0, cutGlow: 0, shadowAlpha: 0.28 + p * 0.72, active: true }
  }
  return { open: 0, intensity: 0, flowDir: 1, robotOffsetY: 0, cutGlow: 0, shadowAlpha: 1, active: false }
}

export interface EnergyPortalSystem {
  group: THREE.Group
  clipPlane: THREE.Plane
  light: THREE.PointLight
  update: (timeSec: number, state: PortalState) => void
  dispose: () => void
}

export function buildEnergyPortal(lowPower = false): EnergyPortalSystem {
  const group = new THREE.Group()
  group.position.set(0, PORTAL_Y, 0)
  group.visible = false

  const clipPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -PORTAL_Y)

  const discGeo = new THREE.PlaneGeometry(3.2, 3.2, 1, 1)
  const discMat = new THREE.ShaderMaterial({
    vertexShader: PORTAL_VERT,
    fragmentShader: PORTAL_FRAG,
    uniforms: {
      uTime: { value: 0 },
      uOpen: { value: 0 },
      uIntensity: { value: 0 },
      uCutGlow: { value: 0 },
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.NormalBlending,
    side: THREE.DoubleSide,
  })
  const discMesh = new THREE.Mesh(discGeo, discMat)
  discMesh.rotation.x = -Math.PI / 2
  group.add(discMesh)

  const collarGeo = new THREE.TorusGeometry(1.06, 0.085, 16, 72)
  const collarMat = new THREE.ShaderMaterial({
    vertexShader: PORTAL_VERT,
    fragmentShader: PLASMA_COLLAR_FRAG,
    uniforms: {
      uTime: { value: 0 },
      uOpen: { value: 0 },
      uIntensity: { value: 0 },
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.NormalBlending,
    side: THREE.DoubleSide,
  })
  const collarMesh = new THREE.Mesh(collarGeo, collarMat)
  collarMesh.rotation.x = -Math.PI / 2
  collarMesh.position.y = 0.025
  group.add(collarMesh)

  const cutGeo = new THREE.TorusGeometry(0.68, 0.032, 12, 56)
  const cutMat = new THREE.MeshBasicMaterial({
    color: 0x67e8f9,
    transparent: true,
    opacity: 0,
    depthWrite: false,
  })
  const cutMesh = new THREE.Mesh(cutGeo, cutMat)
  cutMesh.rotation.x = -Math.PI / 2
  cutMesh.position.y = 0.04
  group.add(cutMesh)

  const count = lowPower ? 72 : 140
  const pGeo = new THREE.BufferGeometry()
  const positions = new Float32Array(count * 3)
  const angles = new Float32Array(count)
  const radii = new Float32Array(count)
  const speeds = new Float32Array(count)
  const phases = new Float32Array(count)
  const sizes = new Float32Array(count)

  for (let i = 0; i < count; i++) {
    angles[i] = Math.random() * Math.PI * 2
    radii[i] = 0.45 + Math.random() * 0.72
    speeds[i] = 0.45 + Math.random() * 0.95
    phases[i] = Math.random()
    sizes[i] = 0.8 + Math.random() * 1.55
  }
  pGeo.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  pGeo.setAttribute('aAngle', new THREE.BufferAttribute(angles, 1))
  pGeo.setAttribute('aRadius', new THREE.BufferAttribute(radii, 1))
  pGeo.setAttribute('aSpeed', new THREE.BufferAttribute(speeds, 1))
  pGeo.setAttribute('aPhase', new THREE.BufferAttribute(phases, 1))
  pGeo.setAttribute('aSize', new THREE.BufferAttribute(sizes, 1))

  const pMat = new THREE.ShaderMaterial({
    vertexShader: PARTICLE_VERT,
    fragmentShader: PARTICLE_FRAG,
    uniforms: {
      uTime: { value: 0 },
      uIntensity: { value: 0 },
      uFlowDir: { value: -1 },
      uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) },
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.NormalBlending,
  })
  const points = new THREE.Points(pGeo, pMat)
  points.frustumCulled = false
  group.add(points)

  const light = new THREE.PointLight(0x22d3ee, 0, 7.5, 1.7)
  light.position.set(0, -0.72, 0.35)

  const update = (timeSec: number, state: PortalState) => {
    group.visible = state.active
    discMat.uniforms.uTime.value = timeSec
    discMat.uniforms.uOpen.value = state.open
    discMat.uniforms.uIntensity.value = state.intensity
    discMat.uniforms.uCutGlow.value = state.cutGlow

    collarMat.uniforms.uTime.value = timeSec
    collarMat.uniforms.uOpen.value = state.open
    collarMat.uniforms.uIntensity.value = state.intensity
    collarMesh.scale.setScalar(Math.max(0.08, state.open))
    collarMesh.rotation.z = timeSec * 0.65

    cutMat.opacity = state.cutGlow * 0.92
    cutMesh.scale.setScalar(0.88 + 0.14 * state.cutGlow)

    pMat.uniforms.uTime.value = timeSec
    pMat.uniforms.uIntensity.value = state.intensity
    pMat.uniforms.uFlowDir.value = state.flowDir

    light.intensity = state.intensity * 7.2
  }

  const dispose = () => {
    discGeo.dispose()
    discMat.dispose()
    collarGeo.dispose()
    collarMat.dispose()
    cutGeo.dispose()
    cutMat.dispose()
    pGeo.dispose()
    pMat.dispose()
  }

  return { group, clipPlane, light, update, dispose }
}
