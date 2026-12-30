// The page: the call window, which holds everything the customer sees, and the internals beside it.
// Under 860 px the window fills the screen and the internals open as a drawer.

import { useEffect, useState, useSyncExternalStore } from 'react'
import { Dialog } from '@base-ui/react/dialog'
import { ActivityIcon, LayoutDashboardIcon, MoonIcon, SunIcon, XIcon } from 'lucide-react'
import { BRAND } from '@/brand'
import { CallWindow } from '@/components/call-window'
import { AICompanion } from '@/components/companion/ai-companion'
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

  return (
    <div data-wide={wide ? 'true' : 'false'} className="app-shell flex h-dvh flex-col overflow-hidden">
      {wide ? (
        <header className="bg-background/70 flex h-14 shrink-0 items-center justify-between border-b border-border/60 px-5 backdrop-blur-xl">
          <Logo live={agent.inCall} />
          {buttons}
        </header>
      ) : null}
      <div className={cn('flex min-h-0 flex-1 items-stretch justify-center', wide && 'p-5')}>
        <main className={cn('relative min-w-0 flex-1', wide && !presenting && 'max-w-3xl')}>
          <div className={cn('pointer-events-none absolute inset-x-0 z-20 flex justify-center transition-all duration-300', panelIsBusy(agent) ? 'top-14' : 'top-8')}>
            <AICompanion
              voiceState={agent.state}
              variant="inline"
              showBubble={false}
              className={cn('pointer-events-auto transition-transform duration-300', panelIsBusy(agent) && 'origin-center scale-95')}
              onClick={() => {
                if (!agent.inCall) void call.start()
              }}
            />
          </div>
          <CallWindow
            call={call}
            agent={agent}
            monitor={monitor}
            actions={wide ? null : buttons}
            className={wide ? 'rounded-3xl border border-border/70 bg-background/95 shadow-[0_2px_6px_rgba(15,23,42,0.04),0_20px_50px_-16px_rgba(15,23,42,0.12)] backdrop-blur-sm' : undefined}
          />
        </main>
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
