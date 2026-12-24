// 24-Dec (owner): what a page is for and how to use it, the same on every main page: beside the page title one plain
// sentence and a small "How to use" button. The button opens a panel - What is this?, How to use it (numbered steps),
// what the colours / labels mean. It never opens by itself; Escape, a click outside or its x closes it and the focus goes
// back to the button (a click into another field keeps its focus there). On a phone the panel is as wide as the screen.
// The frame draws it (Shell.tsx, one line in the title row), so the page files are not touched and the Knowledge graph's
// full screen loses no height. The words are in pageGuideTexts.ts; the page assistant (the robot) is not used here.
import { CircleHelp, X } from 'lucide-react'
import { type ReactNode, useId, useRef, useState } from 'react'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { type Route, useRouter } from '../router'
import { type GuideKey, type GuideTone, PAGE_GUIDES, type PageGuideText } from './pageGuideTexts'

/** The guide of an address (a page without one: null). */
export const guideOf = (kind: Route['kind']): GuideKey | null => (Object.hasOwn(PAGE_GUIDES, kind) ? kind as GuideKey : null)

const TONE: Record<GuideTone, string> = {
  green: 'var(--color-success)', amber: 'var(--color-warning)', orange: 'var(--mm-act, var(--color-warning))',
  red: 'var(--color-destructive)', blue: 'var(--color-primary)', grey: 'var(--color-faint)',
}
const HEAD = 'm-0 text-[13px] leading-snug font-semibold text-heading'
const TEXT = 'm-0 text-[13px] leading-relaxed text-foreground'

/** A text with its *names* of buttons and fields in bold. */
function Words({ children }: { children: string }): ReactNode {
  return children.split('*').map((part, i) => (i % 2
    ? <b key={i} className="font-semibold text-heading">{part}</b> : part))
}

function GuidePanel({ guide, title, onClose }: { guide: PageGuideText; title: ReactNode; onClose: () => void }) {
  return (
    <div className="flex flex-col gap-3.5">
      <section className="flex flex-col gap-1">
        <div className="flex items-start justify-between gap-3">
          {title}
          <button type="button" aria-label="Close" onClick={onClose}
            className="-mt-1 -mr-1.5 inline-flex size-7 flex-none items-center justify-center rounded-full text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring max-[520px]:-mt-2 max-[520px]:size-9">
            <X aria-hidden="true" className="size-4" />
          </button>
        </div>
        <p className={TEXT}><Words>{guide.what}</Words></p>
      </section>
      <section className="flex flex-col gap-1.5">
        <h3 className={HEAD}>How to use it</h3>
        <ol className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label="How to use it">
          {guide.steps.map((step, i) => (
            <li key={step} className="flex gap-2.5">
              <span aria-hidden="true" className="mt-px inline-flex size-5 flex-none items-center justify-center rounded-full bg-primary-soft text-[11px] font-semibold text-primary tabular-nums">{i + 1}</span>
              <span className={TEXT}><Words>{step}</Words></span>
            </li>
          ))}
        </ol>
      </section>
      {guide.labels && (
        <section className="flex flex-col gap-1.5 border-t border-border pt-3">
          <h3 className={HEAD}>{guide.labels.title}</h3>
          <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label={guide.labels.title}>
            {guide.labels.items.map((item) => (
              <li key={item.name} className="flex gap-2.5">
                <span aria-hidden="true" className="mt-[7px] ml-1.5 size-2 flex-none rounded-full" style={{ background: TONE[item.tone] }} />
                <span className="m-0 text-[12.5px] leading-relaxed text-muted-foreground">
                  <b className="font-semibold text-heading">{item.name.replaceAll('*', '')}</b>: <Words>{item.text}</Words>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function Guide({ guide }: { guide: PageGuideText }) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const titleId = useId()
  return (
    <>
      {/* a phone: the title and the button share the first row, the sentence goes under them */}
      <p className="m-0 min-w-0 text-[13px] leading-snug text-muted-foreground max-[760px]:order-last max-[760px]:basis-full" data-page-line="">{guide.line}</p>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          {/* 24 px high on a desktop: the title row keeps its height (lifecycle.css counts on it) */}
          <button ref={button} type="button" data-page-guide=""
            className="inline-flex h-6 flex-none items-center gap-1 rounded-full border border-border bg-card px-2.5 text-[12px] font-medium text-primary transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring max-[760px]:ml-auto max-[760px]:h-8 max-[760px]:px-3">
            <CircleHelp aria-hidden="true" className="size-3.5" />How to use
          </button>
        </PopoverTrigger>
        <PopoverContent ref={panel} align="start" sideOffset={8} collisionPadding={12} aria-labelledby={titleId} tabIndex={-1} data-page-guide-panel=""
          className="ui-scope max-h-(--radix-popover-content-available-height) w-[420px] max-w-[calc(100vw-1.5rem)] overflow-y-auto overscroll-contain p-4 motion-reduce:animate-none max-[520px]:w-[calc(100vw-1.5rem)]"
          onOpenAutoFocus={(e) => { e.preventDefault(); panel.current?.focus() }}
          onCloseAutoFocus={(e) => {
            e.preventDefault()
            const now = document.activeElement
            if (!now || now === document.body || panel.current?.contains(now)) button.current?.focus()
          }}>
          <GuidePanel guide={guide} title={<h2 id={titleId} className={HEAD}>What is this?</h2>} onClose={() => setOpen(false)} />
        </PopoverContent>
      </Popover>
    </>
  )
}

/** The sentence and the "How to use" button of the page on screen; nothing on a page without a guide. */
export default function PageGuide() {
  const key = guideOf(useRouter().route.kind)
  return key && <Guide key={key} guide={PAGE_GUIDES[key]} />
}
