import { HandIcon } from 'lucide-react'
import { BRAND } from '@/brand'
import { BookingConfirmationCard, type ConfirmedBooking } from '@/components/booking-confirmation-card'
import { AICompanion } from '@/components/companion/ai-companion'
import { CustomerPanel, panelIsBusy } from '@/components/customer-panel'
import { VoiceSession } from '@/components/ui/voice-session'
import { cn } from '@/lib/utils'
import type { Call, CallSnapshot } from '@/lib/call'
import type { MonitorSnapshot } from '@/lib/monitor'

function latestConfirmedCab(monitor: MonitorSnapshot): ConfirmedBooking | null {
  const hit = monitor.fires.find((f) => {
    if (f.endpoint !== 'cab_booking' || f.status !== 'ok' || !f.response) return false
    const r = f.response as Record<string, unknown>
    return typeof r.ride_id === 'string' && r.ride_id.startsWith('CAB-') && r.status !== 'no_driver_available'
  })
  if (!hit || !hit.response) return null
  const r = hit.response as Record<string, unknown>
  const req = (hit.request ?? {}) as Record<string, unknown>
  const rawVehicle = String(r.vehicle ?? '')
  const [modelPart, platePart] = rawVehicle.split(',').map((s) => s.trim())
  return {
    rideId: String(r.ride_id),
    pickup: String(r.pickup ?? req.pickup ?? ''),
    drop: String(r.drop ?? req.drop ?? ''),
    time: String(r.time ?? req.time ?? 'now'),
    vehicleModel: modelPart || 'Cab',
    plate: platePart || undefined,
    driver: r.driver ? String(r.driver) : undefined,
    passengers: typeof req.passengers === 'number' ? req.passengers : undefined,
    luggage: typeof req.luggage === 'number' ? req.luggage : undefined,
    paymentMethod: String(r.payment ?? req.payment ?? 'cash'),
    fareInr: Number(r.fare_inr ?? 0),
    currency: r.currency === 'USD' ? 'USD' : 'INR',
    status: String(r.status ?? 'confirmed'),
  }
}

const control =
  'chatcn-focus inline-flex h-9 shrink-0 touch-none items-center gap-1.5 rounded-full px-3 text-sm font-medium select-none disabled:opacity-50'

export function CallWindow({
  call,
  agent,
  monitor,
  actions,
  className,
}: {
  call: Call
  agent: CallSnapshot
  monitor: MonitorSnapshot
  /** Buttons for the window's header, where there is no page around it. */
  actions?: React.ReactNode
  className?: string
}) {
  const { handsFree, holding, busy, muted } = agent
  const confirmedCab = latestConfirmedCab(monitor)
  const isCompact = panelIsBusy(agent) || confirmedCab !== null
  const robotAvatar = (
    <AICompanion
      voiceState={agent.state}
      variant="inline"
      size="avatar"
      showBubble={false}
      onClick={() => {
        if (!agent.inCall) void call.start()
      }}
    />
  )
  const robotStage = (
    <AICompanion
      voiceState={agent.state}
      variant="inline"
      size={isCompact ? 'stage-compact' : 'stage'}
      showBubble={false}
      onClick={() => {
        if (agent.state === 'speaking') call.interrupt()
        else if (!agent.inCall) void call.start()
      }}
    />
  )
  return (
    <VoiceSession
      title={BRAND.name}
      className={className}
      state={agent.state}
      statusLabel={agent.statusLabel}
      segments={agent.segments}
      mode={agent.mode}
      onModeChange={call.setMode}
      muted={muted}
      onMutedChange={call.setMuted}
      inputLevel={call.inputLevel}
      outputLevel={call.outputLevel}
      startedAt={agent.startedAt}
      endedAt={agent.endedAt}
      onStart={call.start}
      onEnd={call.end}
      errorMessage="We can't reach the assistant. Check your internet connection, then reconnect. Nothing in this conversation is lost."
      onReconnect={call.reconnect}
      onInterrupt={call.interrupt}
      onSendText={call.sendText}
      inCall={agent.inCall}
      actions={actions}
      compact={isCompact}
      headerAvatar={agent.mode === 'text' ? robotAvatar : undefined}
      stageVisual={agent.mode === 'voice' ? robotStage : undefined}
      panel={
        <>
          {confirmedCab ? (
            <BookingConfirmationCard
              booking={confirmedCab}
              onTrackRide={(id) => call.sendText(`Check status of ${id}`)}
              onGetSupport={(id) => call.sendText(`I need help with booking ${id}`)}
            />
          ) : null}
          <CustomerPanel agent={agent} monitor={monitor} onTap={call.tap} onResume={call.resume} onPlayDemo={call.playDemo} onStopReplay={call.stopReplay} />
        </>
      }
      controls={{
        children: (
          <>
            <button
              type="button"
              aria-pressed={!handsFree}
              aria-label="Push to talk"
              title={handsFree ? 'Switch to push-to-talk' : 'Switch to hands-free'}
              onClick={() => call.setHandsFree(!handsFree)}
              className={cn(
                control,
                'text-(color:--chatcn-fg-muted) hover:bg-(color:--chatcn-fill-hover)',
                !handsFree && 'bg-(color:--chatcn-fill) text-(color:--chatcn-fg)',
              )}
            >
              <HandIcon aria-hidden="true" className="size-4" />
            </button>
            {handsFree ? null : (
              <button
                type="button"
                data-push-to-talk
                autoFocus
                disabled={busy || muted}
                onPointerDown={(e) => {
                  e.currentTarget.setPointerCapture(e.pointerId)
                  call.press()
                }}
                onPointerUp={call.release}
                onPointerCancel={call.release}
                onContextMenu={(e) => e.preventDefault()}
                className={cn(
                  control,
                  'shadow-(--chatcn-shadow-border)',
                  holding && 'bg-(color:--chatcn-fg) text-(color:--chatcn-bg)',
                )}
              >
                {holding ? 'Release to send' : 'Hold to talk'}
              </button>
            )}
          </>
        ),
      }}
    />
  )
}
