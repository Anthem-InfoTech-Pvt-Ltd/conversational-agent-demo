import { useEffect, useRef, useState } from 'react'
import { Activity, Mic, MicOff, Volume2 } from 'lucide-react'

interface SpeechHealth {
  stt_mode: string
  faster_whisper_installed: boolean
  cuda_devices: number
  configured_model: string
  configured_device: string
  loaded: boolean
  active_device: string | null
  compute_type: string | null
  last_error: string | null
}

/** Development-only Microphone & Dual-STT Diagnostics Panel (in-memory only, zero disk recording). */
export function VoiceDiagnosticsPanel({
  browserTranscript,
  whisperTranscript,
}: {
  browserTranscript?: string
  whisperTranscript?: string
}) {
  const [running, setRunning] = useState(false)
  const [deviceLabel, setDeviceLabel] = useState('Not started')
  const [dbfs, setDbfs] = useState(-60)
  const [noiseFloor, setNoiseFloor] = useState(-52)
  const [clipping, setClipping] = useState(false)
  const [speechActive, setSpeechActive] = useState(false)
  const [health, setHealth] = useState<SpeechHealth | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const rafRef = useRef<number | null>(null)
  const ctxRef = useRef<AudioContext | null>(null)

  useEffect(() => {
    fetch('/api/speech/health')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setHealth(d))
      .catch(() => setHealth(null))
  }, [])

  const stopMic = () => {
    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current)
    rafRef.current = null
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    void ctxRef.current?.close()
    ctxRef.current = null
    setRunning(false)
    setSpeechActive(false)
  }

  const startMic = async () => {
    stopMic()
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false, channelCount: 1 },
      })
      streamRef.current = stream
      const track = stream.getAudioTracks()[0]
      setDeviceLabel(track?.label || 'Default microphone')
      const ctx = new AudioContext()
      ctxRef.current = ctx
      const src = ctx.createMediaStreamSource(stream)
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 512
      src.connect(analyser)
      const data = new Float32Array(analyser.fftSize)
      let floor = -52
      setRunning(true)

      const tick = () => {
        analyser.getFloatTimeDomainData(data)
        let sum = 0
        let peak = 0
        for (let i = 0; i < data.length; i++) {
          const v = data[i]
          sum += v * v
          if (Math.abs(v) > peak) peak = Math.abs(v)
        }
        const rms = Math.sqrt(sum / data.length)
        const db = rms > 1e-5 ? Math.max(-60, 20 * Math.log10(rms)) : -60
        if (db < floor + 6) floor = floor * 0.96 + db * 0.04
        setDbfs(Math.round(db))
        setNoiseFloor(Math.round(floor))
        setClipping(peak >= 0.98)
        setSpeechActive(db > Math.max(-42, floor + 10))
        rafRef.current = requestAnimationFrame(tick)
      }
      tick()
    } catch {
      setDeviceLabel('Microphone permission denied')
    }
  }

  useEffect(() => stopMic, [])

  const pct = Math.max(0, Math.min(100, ((dbfs + 60) / 60) * 100))

  return (
    <div className="rounded-xl border border-border bg-card p-3 text-xs shadow-sm">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-foreground">
          <Activity className="size-3.5 text-teal-600" />
          Voice Diagnostics
        </div>
        <button
          type="button"
          onClick={running ? stopMic : startMic}
          className="inline-flex items-center gap-1 rounded-lg border border-border px-2 py-1 text-[11px] font-medium hover:bg-accent"
        >
          {running ? <MicOff className="size-3" /> : <Mic className="size-3" />}
          {running ? 'Stop' : 'Test Mic'}
        </button>
      </div>

      <div className="space-y-1.5 text-muted-foreground">
        <div className="truncate"><span className="font-medium text-foreground">Device:</span> {deviceLabel}</div>
        <div className="flex items-center gap-2">
          <Volume2 className="size-3 shrink-0" />
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
            <div
              className={`h-full transition-all duration-75 ${clipping ? 'bg-red-500' : speechActive ? 'bg-teal-500' : 'bg-slate-400'}`}
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="w-12 text-right font-mono text-[10px]">{dbfs} dB</span>
        </div>
        <div className="flex justify-between font-mono text-[10px]">
          <span>Floor: {noiseFloor} dB</span>
          <span>VAD: {speechActive ? 'SPEECH' : 'IDLE'}</span>
          <span>{clipping ? 'CLIP!' : 'OK'}</span>
        </div>
        {health ? (
          <div className="rounded-lg bg-muted/60 p-2 font-mono text-[10px]">
            <div>Mode: {health.stt_mode} · Model: {health.configured_model}</div>
            <div>Whisper: {health.faster_whisper_installed ? 'READY' : 'NOT INSTALLED'} · CUDA: {health.cuda_devices}</div>
          </div>
        ) : null}
        <div className="grid grid-cols-2 gap-1.5 pt-1 text-[10px]">
          <div className="rounded-lg border border-border p-1.5">
            <div className="font-semibold text-foreground">Browser STT</div>
            <div className="truncate">{browserTranscript || '—'}</div>
          </div>
          <div className="rounded-lg border border-border p-1.5">
            <div className="font-semibold text-foreground">Whisper STT</div>
            <div className="truncate">{whisperTranscript || '—'}</div>
          </div>
        </div>
      </div>
    </div>
  )
}
