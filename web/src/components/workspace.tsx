// Unified AI video communication workspace:
// One premium container (max 1450px, ~88vh, 24px radius, single shadow) combining:
// - Shared top header (identity, online status, Voice/Text switch, expand video, settings)
// - Integrated 65/35 split (left: chat/map/booking controls, right: live 3D AI receptionist)
// - Responsive tablet & collapsible mobile video layout using a SINGLE persistent WebGL context.

import { useEffect, useMemo, useRef, useState } from 'react'
import { Dialog } from '@base-ui/react/dialog'
import {
  ActivityIcon,
  ChevronDownIcon,
  ChevronUpIcon,
  KeyboardIcon,
  LayoutDashboardIcon,
  Maximize2Icon,
  MicIcon,
  Minimize2Icon,
  MoonIcon,
  SunIcon,
  Volume2Icon,
  VolumeXIcon,
  XIcon,
} from 'lucide-react'
import { BRAND } from '@/brand'
import { CallWindow } from '@/components/call-window'
import {
  DigitalHumanPanel,
  type HumanActionRequest,
} from '@/components/digital-human/digital-human-panel'
import type {
  AttentionTarget,
  HumanAction,
  HumanEmotion,
} from '@/components/digital-human/types'
import { Internals } from '@/components/internals'
import { Button } from '@/components/ui/button'
import { WelcomeScreen } from '@/components/welcome-screen'
import { useTheme } from '@/lib/theme'
import { useVoiceAgent } from '@/lib/use-voice-agent'
import { cn } from '@/lib/utils'

function Logo({ live, statusLabel }: { live: boolean; statusLabel?: string }) {
  return (
    <span className="flex min-w-0 items-center gap-2.5 text-[15px] font-semibold tracking-tight">
      <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-teal-500/20 to-emerald-500/10 text-teal-600 ring-1 ring-teal-500/20 dark:text-teal-400">
        <svg viewBox="0 0 24 24" className="size-4" aria-hidden="true">
          <path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10v4" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
        </svg>
      </span>
      <span className="flex min-w-0 items-center gap-2">
        <span className="truncate">{BRAND.name}</span>
        <span
          className={cn(
            'hidden shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium transition-colors sm:inline-flex',
            live
              ? 'bg-emerald-500/10 text-emerald-700 ring-1 ring-emerald-500/20 dark:text-emerald-300'
              : 'bg-muted text-muted-foreground ring-1 ring-border',
          )}
        >
          <span className={cn('size-1.5 rounded-full', live ? 'animate-pulse bg-emerald-500' : 'bg-muted-foreground/50')} />
          {statusLabel || (live ? 'Live' : 'Online')}
        </span>
      </span>
    </span>
  )
}

interface ScenarioBehavior {
  scenarioLabel: string
  emotion: HumanEmotion
  attention: AttentionTarget
  action: HumanAction
  actionDuration?: number
}

/**
 * Derive authoritative Digital Human emotion, gaze target and workstation action
 * strictly from real conversation & backend state (never guesses or uses mouse tracking).
 */
function deriveScenarioBehavior(opts: {
  voiceState: string
  paused: boolean
  busy: boolean
  bookingConfirmed: boolean
  noDriverAvailable: boolean
  lastAssistantText: string
  viewKind?: string
  viewStep?: number
}): ScenarioBehavior {
  const {
    voiceState,
    paused,
    busy,
    bookingConfirmed,
    noDriverAvailable,
    lastAssistantText,
    viewKind,
    viewStep,
  } = opts
  const low = lastAssistantText.toLowerCase()

  if (paused) {
    return {
      scenarioLabel: 'HUMAN_HANDOFF',
      emotion: 'CONCERNED',
      attention: 'USER_CAMERA',
      action: 'headset_adjust',
      actionDuration: 2.0,
    }
  }
  if (bookingConfirmed) {
    return {
      scenarioLabel: 'BOOKING_CONFIRMED',
      emotion: 'HAPPY',
      attention: 'USER_CAMERA',
      action: 'double_nod',
      actionDuration: 1.6,
    }
  }
  if (noDriverAvailable) {
    return {
      scenarioLabel: 'DRIVER_UNAVAILABLE',
      emotion: 'APOLOGETIC',
      attention: 'COMPUTER_SCREEN',
      action: 'head_tilt',
      actionDuration: 1.8,
    }
  }
  if (voiceState === 'ended') {
    return {
      scenarioLabel: 'CALL_ENDED',
      emotion: 'FRIENDLY',
      attention: 'USER_CAMERA',
      action: 'farewell_wave',
      actionDuration: 2.2,
    }
  }
  if (busy || voiceState === 'thinking') {
    return {
      scenarioLabel: 'SEARCHING_DRIVERS',
      emotion: 'THINKING',
      attention: 'KEYBOARD',
      action: 'typing',
      actionDuration: 2.2,
    }
  }
  if (voiceState === 'error') {
    return {
      scenarioLabel: 'ERROR',
      emotion: 'CONCERNED',
      attention: 'USER_CAMERA',
      action: 'head_tilt',
      actionDuration: 1.6,
    }
  }
  if (/sorry|couldn't|didn't catch|repeat|not here|missing|failed|delay/i.test(low)) {
    return {
      scenarioLabel: 'SUPPORT_OR_CLARIFY',
      emotion: /sorry|not here|failed|delay/i.test(low) ? 'APOLOGETIC' : 'CONFUSED',
      attention: 'USER_CAMERA',
      action: 'head_tilt',
      actionDuration: 1.5,
    }
  }
  if (/thank you|goodbye|have a safe|have a great|bye/i.test(low)) {
    return {
      scenarioLabel: 'FAREWELL',
      emotion: 'FRIENDLY',
      attention: 'USER_CAMERA',
      action: 'farewell_wave',
      actionDuration: 2.2,
    }
  }
  if (viewKind === 'map' || /pickup|where should|destination|route/i.test(low)) {
    return {
      scenarioLabel: 'ROUTE_PLANNING',
      emotion: 'CURIOUS',
      attention: voiceState === 'speaking' ? 'USER_CAMERA' : 'MAP_SCREEN',
      action: 'none',
    }
  }
  if (viewStep === 2 || /suggest|hatchback|sedan|suv|which one/i.test(low)) {
    return {
      scenarioLabel: 'VEHICLE_SELECTION',
      emotion: 'CONFIDENT',
      attention: voiceState === 'speaking' ? 'USER_CAMERA' : 'BOOKING_DETAILS',
      action: 'nod',
      actionDuration: 1.2,
    }
  }
  if (viewStep === 3 || /confirm|upi|cash|payment/i.test(low)) {
    return {
      scenarioLabel: 'FINAL_CONFIRMATION',
      emotion: 'CONFIDENT',
      attention: 'BOOKING_DETAILS',
      action: 'nod',
      actionDuration: 1.2,
    }
  }
  if (/how many|bag|people|passenger|now, or later|schedule|budget/i.test(low)) {
    return {
      scenarioLabel: 'COLLECTING_DETAILS',
      emotion: 'FRIENDLY',
      attention: 'USER_CAMERA',
      action: 'none',
    }
  }
  if (voiceState === 'listening' || voiceState === 'interrupted') {
    return {
      scenarioLabel: 'LISTENING',
      emotion: 'FRIENDLY',
      attention: 'USER_CAMERA',
      action: 'none',
    }
  }
  return {
    scenarioLabel: 'READY',
    emotion: 'FRIENDLY',
    attention: 'USER_CAMERA',
    action: 'none',
  }
}

export function Workspace() {
  const { call, monitor, ...agent } = useVoiceAgent()
  const [theme, setTheme] = useTheme()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [videoExpanded, setVideoExpanded] = useState(false)
  const [mobileVideoCollapsed, setMobileVideoCollapsed] = useState(false)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === ' ' && !e.repeat && agent.inCall && agent.mode === 'voice' && !agent.handsFree) {
        const tag = (e.target as HTMLElement | null)?.tagName
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'BUTTON') return
        e.preventDefault()
        call.press()
      }
    }
    const onUp = (e: KeyboardEvent) => {
      if (e.key === ' ' && !agent.handsFree) call.release()
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('keyup', onUp)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('keyup', onUp)
    }
  }, [call, agent.inCall, agent.mode, agent.handsFree])

  const lastAssistantText = useMemo(() => {
    for (let i = agent.segments.length - 1; i >= 0; i--) {
      const seg = agent.segments[i]
      if (seg.role === 'assistant' && seg.text) return seg.text
    }
    return ''
  }, [agent.segments])

  const bookingConfirmed = monitor.fires.some((f) => {
    if (f.endpoint !== 'cab_booking' || f.status !== 'ok' || !f.response) return false
    const r = f.response as Record<string, unknown>
    return typeof r.ride_id === 'string' && r.ride_id.startsWith('CAB-') && r.status !== 'no_driver_available'
  })

  const noDriverAvailable = useMemo(() => {
    const last = [...monitor.fires].reverse().find((f) => f.endpoint === 'cab_booking')
    if (!last?.response) return false
    const r = last.response as Record<string, unknown>
    return r.status === 'no_driver_available' || /no driver available/i.test(lastAssistantText)
  }, [monitor.fires, lastAssistantText])

  const viewRecord = agent.view as unknown as Record<string, unknown> | null
  const hasActiveTask = Boolean(viewRecord?.task && viewRecord?.stage && viewRecord.stage !== 'booked')
  const hasConversation =
    agent.mode === 'text' ||
    agent.segments.length > 0 ||
    agent.inCall ||
    hasActiveTask ||
    agent.paused ||
    agent.replay !== null
  const hasMapOrBooking = hasActiveTask || bookingConfirmed || viewRecord?.kind === 'map'

  const behavior = deriveScenarioBehavior({
    voiceState: agent.state,
    paused: agent.paused,
    busy: agent.busy,
    bookingConfirmed,
    noDriverAvailable,
    lastAssistantText,
    viewKind: typeof viewRecord?.kind === 'string' ? viewRecord.kind : undefined,
    viewStep: typeof viewRecord?.step === 'number' ? viewRecord.step : undefined,
  })

  // Dynamic intelligent split ratios (smooth 450ms transition, single persistent WebGL context)
  const splitClasses = !hasConversation
    ? { left: 'md:w-[55%] lg:w-[55%]', right: 'md:w-[45%] lg:w-[45%]' }
    : hasMapOrBooking
      ? { left: 'md:w-[64%] lg:w-[70%]', right: 'md:w-[36%] lg:w-[30%]' }
      : { left: 'md:w-[58%] lg:w-[60%]', right: 'md:w-[42%] lg:w-[40%]' }

  const handleSelectService = (id: string) => {
    if (id === 'cab') {
      call.tap({ type: 'choose', value: 'cab_booking' }, 'Book a cab')
    } else if (id === 'food') {
      call.tap({ type: 'choose', value: 'food_ordering' }, 'Order food')
    } else if (id === 'track') {
      call.sendText('Track my current booking or order')
    } else if (id === 'support') {
      call.sendText('I need customer support with an existing request')
    }
  }

  const nonceRef = useRef(0)
  const prevScenarioRef = useRef(behavior.scenarioLabel)
  const [actionRequest, setActionRequest] = useState<HumanActionRequest | null>(null)
  useEffect(() => {
    if (behavior.scenarioLabel !== prevScenarioRef.current) {
      prevScenarioRef.current = behavior.scenarioLabel
      if (behavior.action !== 'none') {
        nonceRef.current += 1
        setActionRequest({
          action: behavior.action,
          nonce: nonceRef.current,
          duration: behavior.actionDuration,
        })
      }
    }
  }, [behavior.scenarioLabel, behavior.action, behavior.actionDuration])

  const dark = theme === 'dark'
  const themeLabel = dark ? 'Switch to light theme' : 'Switch to dark theme'
  const audioLevel = agent.state === 'speaking' ? call.outputLevel : call.inputLevel
  const isVoice = agent.mode === 'voice'

  return (
    <div className="app-shell flex h-dvh w-full items-center justify-center overflow-hidden p-0 md:p-4 lg:p-6">
      {/* SINGLE UNIFIED AI VIDEO COMMUNICATION WORKSPACE */}
      <div
        data-slot="unified-workspace"
        className={cn(
          'bg-background relative flex h-dvh w-full max-w-[1450px] flex-col overflow-hidden',
          'md:h-[88dvh] md:rounded-[24px] md:border md:border-border/75',
          'md:shadow-[0_12px_48px_-14px_rgba(15,23,42,0.16)] dark:md:shadow-[0_16px_56px_-14px_rgba(0,0,0,0.6)]',
        )}
      >
        {/* SHARED HEADER */}
        <header className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-border/60 bg-background/95 px-3.5 md:px-5">
          <Logo live={agent.inCall} statusLabel={agent.statusLabel} />

          <div className="flex items-center gap-1.5 sm:gap-2">
            {/* Shared Voice / Text Mode Switch */}
            <div
              role="group"
              aria-label="Conversation mode"
              className="inline-flex h-8 items-center rounded-full border border-border/70 bg-muted/60 p-0.5 text-xs font-medium"
            >
              <button
                type="button"
                aria-pressed={isVoice}
                onClick={() => call.setMode('voice')}
                className={cn(
                  'inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 transition-colors',
                  isVoice
                    ? 'bg-background text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground',
                )}
              >
                <MicIcon className="size-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Voice</span>
              </button>
              <button
                type="button"
                aria-pressed={!isVoice}
                onClick={() => call.setMode('text')}
                className={cn(
                  'inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 transition-colors',
                  !isVoice
                    ? 'bg-background text-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground',
                )}
              >
                <KeyboardIcon className="size-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Text</span>
              </button>
            </div>

            <span className="mx-0.5 hidden h-4 w-px bg-border sm:block" aria-hidden="true" />

            {/* Speak Replies ON/OFF toggle (independent of microphone availability) */}
            <Button
              variant="ghost"
              size="icon"
              className={cn('size-8 rounded-lg', agent.speakTyped && 'text-teal-600 dark:text-teal-400')}
              aria-label={agent.speakTyped ? 'Mute spoken replies' : 'Speak replies'}
              aria-pressed={agent.speakTyped}
              title={agent.speakTyped ? 'Speak Replies: ON' : 'Speak Replies: OFF'}
              onClick={() => call.setSpeakTyped(!agent.speakTyped)}
            >
              {agent.speakTyped ? <Volume2Icon className="size-4" /> : <VolumeXIcon className="size-4" />}
            </Button>

            {/* Expand Video toggle (controls the single persistent DigitalHumanPanel) */}
            <Button
              variant="ghost"
              size="icon"
              className="hidden size-8 rounded-lg md:inline-flex"
              aria-label={videoExpanded ? 'Exit expanded video' : 'Expand video'}
              title={videoExpanded ? 'Exit expanded video' : 'Expand video'}
              onClick={() => setVideoExpanded((v) => !v)}
            >
              {videoExpanded ? <Minimize2Icon className="size-4" /> : <Maximize2Icon className="size-4" />}
            </Button>

            {/* Mobile collapsible video toggle */}
            <Button
              variant="ghost"
              size="icon"
              className="size-8 rounded-lg md:hidden"
              aria-label={mobileVideoCollapsed ? 'Show receptionist video' : 'Hide receptionist video'}
              title={mobileVideoCollapsed ? 'Show video' : 'Collapse video'}
              onClick={() => setMobileVideoCollapsed((v) => !v)}
            >
              {mobileVideoCollapsed ? <ChevronDownIcon className="size-4" /> : <ChevronUpIcon className="size-4" />}
            </Button>

            <a
              href="/admin"
              className="hidden h-8 items-center gap-1.5 rounded-lg px-2 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:inline-flex"
              title="Open Admin Dashboard"
            >
              <LayoutDashboardIcon className="size-3.5" aria-hidden="true" />
              <span className="hidden lg:inline">Admin</span>
            </a>

            <Button
              variant="ghost"
              size="icon"
              className="size-8 rounded-lg"
              aria-label={themeLabel}
              title={themeLabel}
              onClick={() => setTheme(dark ? 'light' : 'dark')}
            >
              {dark ? <SunIcon className="size-4" /> : <MoonIcon className="size-4" />}
            </Button>

            <Button
              variant="ghost"
              size="icon"
              className="size-8 rounded-lg"
              aria-label="Show debug panel"
              title="Settings & Debug"
              onClick={() => setDrawerOpen(true)}
            >
              <ActivityIcon className="size-4" />
            </Button>
          </div>
        </header>

        {/* INTEGRATED ADAPTIVE SPLIT BODY: Welcome 55/45 -> Chat 60/40 -> Booking/Map 70/30 */}
        <div className="flex min-h-0 flex-1 flex-col-reverse overflow-hidden md:flex-row">
          {/* LEFT SECTION: Premium Welcome Screen (idle) OR Live Conversation/Map/Booking */}
          <main
            className={cn(
              'relative z-10 flex min-h-0 min-w-0 flex-1 flex-col transition-[width] duration-[450ms] ease-[cubic-bezier(0.22,1,0.36,1)]',
              splitClasses.left,
            )}
          >
            {!hasConversation ? (
              <div className="flex h-full min-h-0 flex-col overflow-y-auto">
                <div className="flex min-h-0 flex-1 items-center justify-center">
                  <WelcomeScreen
                    onSelectService={handleSelectService}
                    onPlayDemo={call.playDemo}
                    loadingReplay={agent.loadingReplay}
                  />
                </div>
                {/* Primary Voice Action Footer on Welcome Screen */}
                <div className="flex shrink-0 items-center justify-center border-t border-border/50 bg-background/80 px-4 py-3.5 backdrop-blur-sm">
                  <button
                    type="button"
                    onClick={() => {
                      call.setMode('voice')
                      call.start()
                    }}
                    className={cn(
                      'inline-flex h-11 items-center gap-2.5 rounded-full bg-teal-700 px-6 text-sm font-semibold text-white shadow-[0_6px_20px_-6px_rgba(15,118,110,0.65)] transition-all duration-200',
                      'hover:-translate-y-0.5 hover:bg-teal-800 hover:shadow-[0_10px_24px_-6px_rgba(15,118,110,0.7)]',
                      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/60 dark:bg-teal-400 dark:text-slate-950 dark:hover:bg-teal-300',
                    )}
                  >
                    <MicIcon className="size-4" aria-hidden="true" />
                    Start talking with {BRAND.assistantName}
                  </button>
                </div>
              </div>
            ) : (
              <CallWindow
                call={call}
                agent={agent}
                monitor={monitor}
                hideHeader
                className="h-full min-h-0 flex-1 bg-transparent"
              />
            )}
          </main>

          {/* RIGHT SECTION: Full-height Integrated 3D AI Receptionist (single persistent WebGL context) */}
          <aside
            className={cn(
              'relative shrink-0 overflow-hidden border-b border-border/60 transition-[height,width] duration-[450ms] ease-[cubic-bezier(0.22,1,0.36,1)] md:h-auto md:border-b-0 md:border-l',
              splitClasses.right,
              mobileVideoCollapsed ? 'h-0 border-b-0 md:h-auto md:border-l' : 'h-56 md:h-auto',
            )}
          >
            <DigitalHumanPanel
              embedded
              expanded={videoExpanded}
              onExpandedChange={setVideoExpanded}
              voiceState={agent.state}
              statusLabel={agent.statusLabel}
              audioLevel={audioLevel}
              emotion={behavior.emotion}
              attention={behavior.attention}
              actionRequest={actionRequest}
              lastAssistantText={lastAssistantText}
              scenarioLabel={behavior.scenarioLabel}
            />
          </aside>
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
