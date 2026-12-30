import { useState } from 'react'
import { Calendar, Car, Check, Copy, CreditCard, Headphones, MapPin, Navigation, Ticket, User, Users } from 'lucide-react'

export interface ConfirmedBooking {
  rideId: string
  pickup: string
  drop: string
  time: string
  vehicleModel: string
  plate?: string
  driver?: string
  passengers?: number
  luggage?: number
  paymentMethod?: string
  fareInr: number
  status: string
}

interface BookingConfirmationCardProps {
  booking: ConfirmedBooking
  onTrackRide: (rideId: string) => void
  onGetSupport: (rideId: string) => void
}

export function BookingConfirmationCard({
  booking,
  onTrackRide,
  onGetSupport,
}: BookingConfirmationCardProps) {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(booking.rideId)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Fallback ignored cleanly if clipboard unavailable.
    }
  }

  const formattedFare = new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(booking.fareInr)

  const paxLabel = booking.passengers ? `${booking.passengers} Passenger${booking.passengers === 1 ? '' : 's'}` : null
  const bagLabel = typeof booking.luggage === 'number' ? `${booking.luggage} Bag${booking.luggage === 1 ? '' : 's'}` : null
  const metaLine = [paxLabel, bagLabel].filter(Boolean).join(' · ')

  return (
    <div
      data-slot="booking-confirmation-card"
      className="mx-auto my-2 w-full max-w-md rounded-2xl border border-emerald-500/25 bg-card/95 p-4 shadow-sm backdrop-blur-sm"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="grid size-6 place-items-center rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">
            <Check className="size-3.5" />
          </span>
          <span className="text-sm font-semibold tracking-tight text-foreground">Ride Confirmed</span>
        </div>
        <span className="rounded-full bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium capitalize text-emerald-700 dark:text-emerald-300">
          {booking.status.replace(/_/g, ' ')}
        </span>
      </div>

      <div className="mb-3 flex items-center gap-2 text-sm font-medium text-foreground">
        <MapPin className="size-3.5 shrink-0 text-teal-600 dark:text-teal-400" />
        <span className="truncate">{booking.pickup}</span>
        <span className="text-muted-foreground">→</span>
        <span className="truncate">{booking.drop}</span>
      </div>

      <div className="grid grid-cols-1 gap-1.5 text-xs text-muted-foreground">
        <div className="flex items-center gap-2">
          <Calendar className="size-3.5 shrink-0" />
          <span>{booking.time}</span>
        </div>
        <div className="flex items-center gap-2">
          <Car className="size-3.5 shrink-0" />
          <span className="truncate">{booking.vehicleModel}</span>
        </div>
        {booking.driver ? (
          <div className="flex items-center gap-2">
            <User className="size-3.5 shrink-0" />
            <span>{booking.driver}</span>
          </div>
        ) : null}
        {booking.plate ? (
          <div className="flex items-center gap-2">
            <Navigation className="size-3.5 shrink-0" />
            <span className="font-mono text-[11px]">{booking.plate}</span>
          </div>
        ) : null}
        {metaLine ? (
          <div className="flex items-center gap-2">
            <Users className="size-3.5 shrink-0" />
            <span>{metaLine}</span>
          </div>
        ) : null}
        <div className="flex items-center gap-2">
          <CreditCard className="size-3.5 shrink-0" />
          <span className="uppercase">{booking.paymentMethod || 'cash'}</span>
          <span>·</span>
          <span className="font-semibold text-foreground">{formattedFare}</span>
        </div>
        <div className="flex items-center gap-2 pt-0.5">
          <Ticket className="size-3.5 shrink-0 text-teal-600 dark:text-teal-400" />
          <span className="font-mono text-xs font-semibold text-foreground">{booking.rideId}</span>
        </div>
      </div>

      <div className="mt-3.5 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => onTrackRide(booking.rideId)}
          className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-teal-600 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-teal-700"
        >
          Track Ride
        </button>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition hover:bg-accent"
        >
          {copied ? <Check className="size-3 text-emerald-600" /> : <Copy className="size-3" />}
          {copied ? 'Copied' : 'Copy ID'}
        </button>
        <button
          type="button"
          onClick={() => onGetSupport(booking.rideId)}
          className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition hover:bg-accent"
        >
          <Headphones className="size-3" />
          Get Support
        </button>
      </div>
    </div>
  )
}
