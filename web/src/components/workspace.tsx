// The page: the call window, which holds everything the customer sees, and the internals beside it.
// Under 860 px the window fills the screen and the internals open as a drawer.

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Dialog } from '@base-ui/react/dialog'
import { ActivityIcon, LayoutDashboardIcon, MoonIcon, SunIcon, XIcon } from 'lucide-react'
import { BRAND } from '@/brand'
import { AICompanion } from '@/components/companion/ai-companion'
import { CallWindow } from '@/components/call-window'
import { panelIsBusy } from '@/components/customer-panel'
import { Internals } from '@/components/internals'
import { Button } from '@/components/ui/button'
import { useTheme } from '@/lib/theme'
import { useVoiceAgent } from '@/lib/use-voice-agent'
import { cn } from '@/lib/utils'

const WIDE = window.matchMedia('(min-width: 860px)')

function useWide() {
  return useSyncExternalStore(
    (changed) => {
      WIDE.addEventListener('change', changed)
      return () => WIDE.removeEventListener('change', changed)
    },
    () => WIDE.matches,
  )
}

/** Presentation mode, kept in the address as ?present so a link can open in it. */
function usePresenting() {
  const [presenting] = useState(() => new URLSearchParams(window.location.search).has('present'))
  return [presenting] as const
}

function Logo({ live }: { live?: boolean }) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-(--brand)/10 text-(--brand) ring-1 ring-(--brand)/20">
        <svg viewBox="0 0 24 24" aria-hidden="true" className="size-4.5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
          <path d={BRAND.mark} />
        </svg>
      </div>
      <div className="flex min-w-0 items-center gap-2">
        <span className="truncate text-[15px] font-semibold tracking-tight">{BRAND.logoText}</span>
        <span
          className={cn(
            'hidden items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset sm:inline-flex',
            live
              ? 'bg-emerald-500/10 text-emerald-700 ring-emerald-500/25 dark:text-emerald-400'
              : 'bg-background text-muted-foreground ring-border',
          )}
        >
          <span className={cn('size-1.5 rounded-full', live ? 'animate-pulse bg-emerald-500' : 'bg-(--brand)')} />
          {live ? 'Live' : 'Ready'}
        </span>
      </div>
    </div>
  )
}

export function Workspace() {
  const { call, monitor, ...agent } = useVoiceAgent()
  const [theme, setTheme] = useTheme()
  const [presenting] = usePresenting()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const wide = useWide()

  // /?replay=demo plays static/replays/demo.json.
  useEffect(() => {
    const name = new URLSearchParams(window.location.search).get('replay')
    if (name === null) return
    void call.playRecording(name || 'demo')
    return call.stopReplay
  }, [call])

  const dark = theme === 'dark'
  const themeLabel = dark ? 'Switch to light theme' : 'Switch to dark theme'
  const buttons = (
    <div className="flex shrink-0 items-center gap-1">
      <a
        href="/admin"
        title="Open Fleet Admin Panel"
        className="text-muted-foreground hover:text-foreground hover:bg-background inline-flex h-8 items-center gap-1.5 rounded-lg border border-transparent px-2.5 text-xs font-medium transition-colors hover:border-border"
      >
        <LayoutDashboardIcon className="size-3.5" aria-hidden="true" />
        <span className="hidden sm:inline">Admin</span>
      </a>
      <span className="bg-border mx-0.5 h-4 w-px" aria-hidden="true" />
      <Button variant="ghost" size="icon" className="size-8 rounded-lg" aria-label={themeLabel} title={themeLabel} onClick={() => setTheme(dark ? 'light' : 'dark')}>
        {dark ? <SunIcon className="size-4" /> : <MoonIcon className="size-4" />}
      </Button>
      <Button variant="ghost" size="icon" className="size-8 rounded-lg" aria-label="Show debug panel" title="Show debug panel" onClick={() => setDrawerOpen(true)}>
        <ActivityIcon className="size-4" />
      </Button>
    </div>
  )

  const conversationActive = agent.inCall || agent.segments.length > 0 || panelIsBusy(agent)
  const targetSlot: 'centered' | 'docked-right' = conversationActive ? 'docked-right' : 'centered'

  // Single persistent WebGL robot orchestrated by the in-scene GLSL portal (2400ms).
  // Container snaps ONLY at 1200ms while robot is physically clipped below the portal plane.
  const [visualSlot, setVisualSlot] = useState<'centered' | 'docked-right'>(targetSlot)
  const [teleportKey, setTeleportKey] = useState(0)
  const [teleporting, setTeleporting] = useState(false)
  const pendingSlotRef = useRef<'centered' | 'docked-right'>(targetSlot)
  const activeSlotRef = useRef<'centered' | 'docked-right'>(targetSlot)

  useEffect(() => {
    if (!wide) {
      setVisualSlot(targetSlot)
      setTeleporting(false)
      activeSlotRef.current = targetSlot
      pendingSlotRef.current = targetSlot
      return
    }
    if (targetSlot === activeSlotRef.current) return
    activeSlotRef.current = targetSlot
    pendingSlotRef.current = targetSlot
    setTeleporting(true)
    setTeleportKey((k) => k + 1)
  }, [targetSlot, wide])

  const handleTeleportMidpoint = useCallback(() => {
    setVisualSlot(pendingSlotRef.current)
  }, [])

  const handleTeleportComplete = useCallback(() => {
    setTeleporting(false)
  }, [])

  const dockedRight = wide && visualSlot === 'docked-right'

  return (
    <div data-wide={wide ? 'true' : 'false'} className="app-shell flex h-dvh flex-col overflow-hidden">
      {wide ? (
        <header className="bg-background/70 flex h-14 shrink-0 items-center justify-between border-b border-border/60 px-5 backdrop-blur-xl">
          <Logo live={agent.inCall} />
          {buttons}
        </header>
      ) : null}
      <div className={cn('relative flex min-h-0 flex-1 items-stretch justify-center overflow-hidden', wide && 'p-5')}>
        <main
          className={cn(
            'relative z-10 min-w-0 flex-1 transition-transform duration-700 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none',
            wide && !presenting && 'max-w-3xl',
            wide && conversationActive && 'lg:-translate-x-[112px] xl:-translate-x-[132px] 2xl:-translate-x-[148px]',
          )}
        >
          <CallWindow
            call={call}
            agent={agent}
            monitor={monitor}
            actions={wide ? null : buttons}
            className={wide ? 'rounded-3xl border border-border/70 bg-background/95 shadow-[0_2px_6px_rgba(15,23,42,0.04),0_20px_50px_-16px_rgba(15,23,42,0.12)] backdrop-blur-sm' : undefined}
          />
        </main>

        {/* ONLY ONE persistent 3D WebGL robot instance on the entire page (zero duplicates ever!). */}
        <div
          data-robot-position={visualSlot}
          className={cn(
            'pointer-events-none fixed z-30 flex flex-col items-center',
            'left-3 top-2 translate-x-0 translate-y-0',
            wide && visualSlot === 'centered' && 'lg:absolute lg:left-1/2 lg:top-[30%] lg:-translate-x-1/2 lg:-translate-y-1/2',
            wide && visualSlot === 'docked-right' && 'lg:absolute lg:left-[min(calc(50%+286px),calc(100%-268px))] lg:top-1/2 lg:translate-x-0 lg:-translate-y-1/2 xl:left-[min(calc(50%+268px),calc(100%-300px))] 2xl:left-[min(calc(50%+256px),calc(100%-320px))]',
          )}
        >
          <div className="pointer-events-auto">
            <AICompanion
              voiceState={agent.state}
              variant="inline"
              size={!wide ? 'avatar' : dockedRight ? 'hero' : 'stage'}
              teleportKey={teleportKey}
              onTeleportMidpoint={handleTeleportMidpoint}
              onTeleportComplete={handleTeleportComplete}
              onClick={() => {
                if (agent.state === 'speaking') call.interrupt()
                else if (!agent.inCall) void call.start()
              }}
            />
          </div>
          {dockedRight && !teleporting ? (
            <span className="mt-1 rounded-full border border-border/60 bg-background/85 px-3.5 py-1 text-xs font-medium capitalize text-muted-foreground shadow-sm backdrop-blur-sm transition-opacity duration-300">
              {agent.statusLabel || (agent.state === 'idle' ? 'Ready' : agent.state)}
            </span>
          ) : null}
        </div>
      </div>
      <Dialog.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
        <Dialog.Portal>
          <Dialog.Backdrop className="fixed inset-0 z-40 bg-black/40 transition-opacity data-ending-style:opacity-0 data-starting-style:opacity-0 motion-reduce:transition-none" />
          <Dialog.Popup className="bg-muted text-foreground fixed inset-y-0 right-0 z-50 flex w-[min(26rem,92vw)] flex-col shadow-xl transition-transform duration-200 outline-none data-ending-style:translate-x-full data-starting-style:translate-x-full motion-reduce:transition-none">
            <div className="flex h-12 shrink-0 items-center justify-between ps-4 pe-2">
              <Dialog.Title className="font-medium">Internals</Dialog.Title>
              <Dialog.Close render={<Button variant="ghost" size="icon" aria-label="Close internals" />}>
                <XIcon />
              </Dialog.Close>
            </div>
            <div className="chatcn-scroll min-h-0 flex-1 overflow-y-auto px-3 pb-3">
              <Internals call={call} agent={agent} monitor={monitor} onSent={() => setDrawerOpen(false)} />
            </div>
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  )
}
