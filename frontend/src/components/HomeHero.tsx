// The welcome banner at the top of Home: the greeting (with a wave), a short line, the India-time clock (the same
// text the top bar of the other pages shows, changing every minute - Home has no top bar), the sales month we
// are in and the FY, the 4 headline numbers (23-Nov: what a manager sees first - net sales of the FY so far, of the
// last sales month, the open orders and the ML forecast of the next month), and a quick start with example
// questions (a click opens the Ask page with the question in its box - nothing is asked until Ask is pressed).
// The headline tiles sit in one row under the greeting: 4 across where the banner is wide (880 px and more), 2 x 2
// from 460 px, one under the other on a phone. Each has a small label, the number, a green / red chip with the
// change (when there is one) and a small note; the forecast has a dashed border and an "ML estimate" tag, so
// nobody takes it for real sales.
// It moves a little, calmly: a soft light sweeps slowly over the light blue background, a few soft shapes
// drift, the text fades in line by line the first time it shows and the hand waves once. None of that when the
// person asked for less motion (the class "mi-hero-motion" is then never set; HomeHero.css also checks it, and
// app.css stops every animation then too). On a wide banner a small machine drawing (HeroFactory.tsx: gears and a
// working pump) sits on the right under the clock; the banner is a container, so the drawing hides where it is narrow.
// The banner is light: white fading into a pale blue (the brand mixed into the card colour), the text in the
// theme's heading / muted colours, the pills and chips white with a light blue border and blue text, a thin
// border and a soft shadow like the cards. The ground, border and shadow are in HomeHero.css (theme variables),
// so in the dark theme the same rules give a dark card with a touch of blue.
import { ArrowRight, Clock3, Sparkles, TrendingDown, TrendingUp } from 'lucide-react'
import type { CSSProperties } from 'react'
import { useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { wantsMotion } from '../charts/chartOption'
import { Link } from '../router'
import type { HomeCalendar, HomeHeadline } from '../types'
import HeroFactory from './HeroFactory'
import { istText, useMinute } from './Shell'
import './HomeHero.css'

/** "Good morning / afternoon / evening" by the time on this computer. */
export function greeting(hour: number): string {
  if (hour < 12) return 'Good morning'
  if (hour < 17) return 'Good afternoon'
  return 'Good evening'
}

/** The place of a part in the fade-in (each one starts 60 ms after the one before). */
function step(i: number): CSSProperties {
  return { '--i': i } as CSSProperties
}

/** A change written with its sign and one decimal: '+20.1%', '-5.0%', '0.0%'. */
export function changeText(pct: number): string {
  const tenths = Math.round(pct * 10)
  const one = (Math.abs(tenths) / 10).toFixed(1)
  return tenths > 0 ? `+${one}%` : tenths < 0 ? `-${one}%` : `${one}%`
}

/** One headline number: label, the number, the change chip (green up / red down) and the note. */
function HeadlineTile({ item, order }: { item: HomeHeadline; order: number }) {
  const estimate = item.key === 'next_forecast'
  const pct = item.change_pct
  const tenths = typeof pct === 'number' && Number.isFinite(pct) ? Math.round(pct * 10) : null
  const direction = tenths === null ? null : tenths > 0 ? 'up' : tenths < 0 ? 'down' : 'flat'
  const Arrow = direction === 'down' ? TrendingDown : TrendingUp
  return (
    <li data-headline={item.key} data-estimate={estimate ? '' : undefined} style={step(5 + order)}
      className={cn('mi-hero-in flex min-w-0 flex-col gap-1.5 rounded-xl border px-3.5 py-3',
        estimate ? 'border-dashed border-primary/45 bg-primary-soft/70' : 'border-primary/15 bg-card/85 shadow-xs')}>
      <div className="flex items-start justify-between gap-2">
        <span data-slot="headline-label" className="min-w-0 text-[11px] leading-snug font-semibold tracking-[.05em] text-muted-foreground uppercase">
          {item.label}
        </span>
        {estimate && (
          <span data-slot="estimate-tag"
            className="inline-flex flex-none items-center gap-1 rounded-full border border-primary/25 bg-card px-1.5 py-px text-[10px] font-semibold whitespace-nowrap text-primary">
            <Sparkles aria-hidden="true" className="size-3" />ML estimate
          </span>
        )}
      </div>
      <span data-slot="headline-value" className="text-[22px] leading-tight font-semibold text-heading tabular-nums [overflow-wrap:anywhere]">
        {item.text || '-'}
      </span>
      {direction && pct !== null && (
        <Badge variant={direction === 'up' ? 'success' : direction === 'down' ? 'destructive' : 'secondary'} data-change={direction}
          className="h-auto max-w-full justify-start py-0.5 text-left text-[11.5px] whitespace-normal">
          {direction !== 'flat' && <Arrow aria-hidden="true" />}
          <span><span className="font-semibold tabular-nums">{changeText(pct)}</span>{item.change_note ? ` ${item.change_note}` : ''}</span>
        </Badge>
      )}
      {item.note && <span className="text-[11.5px] leading-snug text-muted-foreground">{item.note}</span>}
    </li>
  )
}

export default function HomeHero({ name, calendar, loading, examples, headline }:
  { name: string; calendar: HomeCalendar | null | undefined; loading: boolean; examples: string[];
    headline?: HomeHeadline[] | null }) {
  const now = useMinute()
  const [motion] = useState(wantsMotion) // decided once, when the banner first shows
  // the pills (month, FY, clock) and the example chips: white with a light blue border and blue text
  const pill = 'border-primary/20 bg-card text-primary'
  return (
    <section aria-label="Welcome" data-motion={motion ? 'on' : 'off'}
      className={cn('mi-hero @container relative overflow-hidden rounded-2xl text-foreground',
        motion && 'mi-hero-motion')}>
      {/* the pattern: a soft grid of faint blue dots fading in towards the right, the slow light, a blue glow in the
          corner and two soft shapes (all only for the eye, behind the text) */}
      <div aria-hidden="true" className="mi-hero-dots" />
      <div aria-hidden="true" className="mi-hero-sheen" />
      <div aria-hidden="true" className="mi-hero-orb mi-hero-orb-glow" />
      <div aria-hidden="true" className="mi-hero-orb mi-hero-orb-soft" />
      <div aria-hidden="true" className="mi-hero-orb mi-hero-orb-ring" />

      <div className="relative flex flex-wrap items-start justify-between gap-x-8 gap-y-4 px-7 pt-6 pb-5 max-[760px]:px-4.5 max-[760px]:pt-5">
        <HeroFactory motion={motion} />
        <div className="flex min-w-0 flex-col gap-2.5">
          <h2 className="mi-hero-in m-0 text-[27px] leading-tight font-semibold text-heading max-[760px]:text-[22px]" style={step(0)}>
            {greeting(now.getHours())}, {name} <span aria-hidden="true" className="mi-hero-wave">👋</span>
          </h2>
          <p className="mi-hero-in text-[13.5px] leading-relaxed text-muted-foreground" style={step(1)}>
            Ask the company data a question in plain English - here is where things stand today.
          </p>
          {(loading || calendar) && (
            <ul className="mt-0.5 flex flex-wrap gap-1.5" aria-label="Today">
              {loading ? (
                <li><Skeleton className="h-6 w-60 max-w-full rounded-full bg-primary/10" /></li>
              ) : calendar ? (
                <>
                  <li className="mi-hero-in" style={step(2)}>
                    <Badge variant="outline" className={cn(pill, 'h-auto py-1 font-semibold whitespace-normal')}>
                      Sales month {calendar.month} · {calendar.month_from} to {calendar.month_to}
                    </Badge>
                  </li>
                  <li className="mi-hero-in" style={step(3)}><Badge variant="outline" className={cn(pill, 'py-1')}>{calendar.fy_label}</Badge></li>
                </>
              ) : null}
            </ul>
          )}
        </div>
        {/* the clock: the date and time in India, on a white pill (above the greeting on a phone) */}
        <p data-slot="hero-clock"
          className={cn('mi-hero-in flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-[12.5px] font-medium whitespace-nowrap tabular-nums shadow-xs max-[760px]:order-first max-[760px]:whitespace-normal', pill)}
          style={step(1)}>
          <Clock3 aria-hidden="true" className="size-3.5 flex-none opacity-85" />
          <time dateTime={now.toISOString()}>{istText(now)}</time>
        </p>
      </div>

      {/* the 4 headline numbers: 4 across on a wide banner, 2 x 2 from 460 px, 1 a row on a phone (the banner is the
          container, so the menu's width is already taken off) */}
      {(loading || (headline && headline.length > 0)) && (
        <div className="relative px-7 pb-5 max-[760px]:px-4.5">
          <ul aria-label="Headline numbers" data-slot="hero-headline"
            className="grid grid-cols-1 gap-2.5 @min-[460px]:grid-cols-2 @min-[880px]:grid-cols-4">
            {loading
              ? Array.from({ length: 4 }, (_, i) => <li key={i}><Skeleton className="h-[104px] w-full rounded-xl bg-primary/10" /></li>)
              : headline?.map((item, i) => <HeadlineTile key={item.key} item={item} order={i} />)}
          </ul>
        </div>
      )}

      {/* quick start: the Ask page opens with the question in its box - nothing is sent until Ask is pressed */}
      {examples.length > 0 && (
        <div className="mi-hero-in mi-hero-strip relative flex flex-wrap items-center gap-x-2.5 gap-y-2 border-t border-primary/10 px-7 py-3 max-[760px]:px-4.5"
          style={step(headline?.length ? 9 : 4)}>
          <span className="text-[11px] font-semibold tracking-[.06em] text-muted-foreground uppercase" id="home-try">Try a question</span>
          <ul className="flex min-w-0 flex-wrap gap-2" aria-labelledby="home-try">
            {examples.map((example) => (
              <li key={example} className="min-w-0 max-w-full">
                <Link to={`/new?q=${encodeURIComponent(example)}`}
                  className="flex max-w-full items-center gap-1.5 rounded-full border border-primary/20 bg-card px-3 py-1 text-[12.5px] font-medium text-primary! transition-colors outline-none hover:border-primary/45 hover:bg-primary-soft hover:text-primary-hover! focus-visible:ring-3 focus-visible:ring-ring/40">
                  <span className="min-w-0 [overflow-wrap:anywhere]">{example}</span>
                  <ArrowRight aria-hidden="true" className="size-3.5 flex-none opacity-80" />
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
