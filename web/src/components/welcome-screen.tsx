import { CarIcon, HeadsetIcon, MapPinIcon, PlayIcon, UtensilsIcon } from 'lucide-react'
import { BRAND } from '@/brand'
import { cn } from '@/lib/utils'

function getTimeGreeting(): string {
  const h = new Date().getHours()
  if (h < 12) return 'Good morning!'
  if (h < 17) return 'Good afternoon!'
  return 'Good evening!'
}

const SERVICE_CARDS: {
  id: string
  title: string
  desc: string
  tone: string
  Icon: typeof CarIcon
}[] = [
  {
    id: 'cab',
    title: 'Book a Cab',
    desc: 'Live routes, fares and driver availability.',
    tone: 'bg-teal-500/10 text-teal-700 dark:text-teal-300 group-hover:bg-teal-500/15',
    Icon: CarIcon,
  },
  {
    id: 'food',
    title: 'Order Food',
    desc: 'Explore menus and place orders.',
    tone: 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 group-hover:bg-emerald-500/15',
    Icon: UtensilsIcon,
  },
  {
    id: 'track',
    title: 'Track an Order',
    desc: 'Check your current booking or order.',
    tone: 'bg-sky-500/10 text-sky-700 dark:text-sky-300 group-hover:bg-sky-500/15',
    Icon: MapPinIcon,
  },
  {
    id: 'support',
    title: 'Customer Support',
    desc: 'Get assistance with existing requests.',
    tone: 'bg-amber-500/10 text-amber-700 dark:text-amber-300 group-hover:bg-amber-500/15',
    Icon: HeadsetIcon,
  },
]

export function WelcomeScreen({
  onSelectService,
  onPlayDemo,
  loadingReplay = false,
  className,
}: {
  onSelectService: (id: string) => void
  onPlayDemo: () => void
  loadingReplay?: boolean
  className?: string
}) {
  const greeting = getTimeGreeting()

  return (
    <div
      data-slot="welcome-screen"
      className={cn(
        'flex h-full w-full flex-col items-center justify-center px-5 py-6 sm:px-8',
        'bg-gradient-to-b from-teal-500/[0.03] via-transparent to-emerald-500/[0.02]',
        className,
      )}
    >
      <div className="flex w-full max-w-xl flex-col items-center text-center">
        {/* Subtle animated audio waveform */}
        <div
          aria-hidden="true"
          className="mb-4 flex h-7 items-center justify-center gap-1 rounded-full bg-teal-500/10 px-3.5 ring-1 ring-teal-500/15"
        >
          <span className="h-2 w-0.5 animate-pulse rounded-full bg-teal-600/80 dark:bg-teal-400" />
          <span className="h-3.5 w-0.5 animate-pulse rounded-full bg-teal-600 dark:bg-teal-400 [animation-delay:140ms]" />
          <span className="h-5 w-0.5 animate-pulse rounded-full bg-teal-500 dark:bg-teal-300 [animation-delay:280ms]" />
          <span className="h-3 w-0.5 animate-pulse rounded-full bg-teal-600 dark:bg-teal-400 [animation-delay:420ms]" />
          <span className="h-2 w-0.5 animate-pulse rounded-full bg-teal-600/80 dark:bg-teal-400 [animation-delay:560ms]" />
        </div>

        {/* Dynamic local-time greeting */}
        <span className="mb-1.5 text-xs font-semibold uppercase tracking-[0.14em] text-teal-700 dark:text-teal-400">
          {greeting}
        </span>

        {/* Main heading */}
        <h1 className="text-foreground text-2xl font-semibold tracking-tight text-balance sm:text-[1.95rem]/[2.35rem]">
          How can I help you today?
        </h1>

        {/* Supporting text */}
        <p className="text-muted-foreground mt-2 max-w-md text-sm leading-relaxed text-pretty sm:text-[15px]">
          I&apos;m <span className="text-foreground font-medium">{BRAND.assistantName}</span>, your AI receptionist. You can speak naturally in English, Hindi or Hinglish.
        </p>

        {/* Four interactive service cards */}
        <div className="mt-7 grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
          {SERVICE_CARDS.map(({ id, title, desc, tone, Icon }) => (
            <button
              key={id}
              type="button"
              onClick={() => onSelectService(id)}
              className={cn(
                'group flex items-start gap-3.5 rounded-2xl border border-border/75 bg-card/85 p-4 text-left',
                'shadow-[0_1px_2px_rgba(15,23,42,0.03)] transition-all duration-200',
                'hover:-translate-y-0.5 hover:border-teal-500/35 hover:bg-card hover:shadow-[0_8px_24px_-12px_rgba(15,118,110,0.22)]',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/50',
              )}
            >
              <span className={cn('grid size-10 shrink-0 place-items-center rounded-xl transition-colors', tone)}>
                <Icon className="size-4.5" aria-hidden="true" />
              </span>
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-foreground text-sm font-semibold tracking-tight">{title}</span>
                <span className="text-muted-foreground text-xs leading-snug">{desc}</span>
              </span>
            </button>
          ))}
        </div>

        {/* Secondary action: Play demo */}
        <button
          type="button"
          disabled={loadingReplay}
          onClick={onPlayDemo}
          className="text-muted-foreground hover:text-foreground hover:bg-muted/70 mt-5 inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors disabled:opacity-50"
        >
          <PlayIcon className="size-3.5 text-teal-600 dark:text-teal-400" aria-hidden="true" />
          {loadingReplay ? 'Loading demo…' : 'Play guided demo'}
        </button>
      </div>
    </div>
  )
}
