// The start screen of the Ask page (a new / empty chat): in the middle of the page a big heading, one grey
// line, the question box (AskPage passes it in as children, so the box stays AskPage's own) and under it
// four starter cards - Sales, Customers, Open orders, Stock - and a row of small ML questions (forecast, at-risk
// customers, groups, cross-sell, reorder). A click puts the question in the box; the user presses send.
// 10-Dec: every question here is the AI's of the day (useSuggestions, GET /api/suggestions) - none is written in the
// code; a card or chip the AI wrote no question for is left out (before the first day's were made: none).
// Drawn with Tailwind token classes only, so it follows the light and the dark theme.
import type { ReactNode } from 'react'
import { Boxes, ClipboardList, Sparkles, TrendingUp, Users, type LucideIcon } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useSuggestions } from '../suggestions'
import type { Suggestions } from '../types'

type StarterKey = keyof Suggestions['starters']
type MlKey = keyof Suggestions['ml']
// the cards: their title and picture (the question on each is the AI's)
const STARTERS: { key: StarterKey; title: string; icon: LucideIcon }[] = [
  { key: 'sales', title: 'Sales', icon: TrendingUp },
  { key: 'customers', title: 'Customers', icon: Users },
  { key: 'orders', title: 'Open orders', icon: ClipboardList },
  { key: 'stock', title: 'Stock', icon: Boxes },
]
const ML_KEYS: MlKey[] = ['forecast', 'risk', 'segments', 'cross_sell', 'reorder']

export default function AskStart({ onPick, children }: { onPick: (question: string) => void; children: ReactNode }) {
  const day = useSuggestions()
  const starters = STARTERS.flatMap((starter) => {
    const question = day?.starters[starter.key]
    return question ? [{ ...starter, question }] : []
  })
  const mlQuestions = ML_KEYS.flatMap((key) => (day?.ml[key] ? [day.ml[key] as string] : []))
  return (
    <div id="welcome" className="mx-auto my-auto flex w-full max-w-[760px] flex-col items-center px-1 pt-10 pb-6 max-[700px]:pt-4">
      <h2 className="text-center text-[32px] leading-tight font-bold tracking-tight text-heading max-[700px]:text-2xl">
        What would you like to know?
      </h2>
      <p className="mt-2.5 max-w-[560px] text-center text-sm leading-relaxed text-muted-foreground">
        Ask about sales, customers, orders, stock, forecasts and the company documents - in plain English.
      </p>

      <div className="mt-7 w-full max-[700px]:mt-5">{children}</div>

      {starters.length > 0 && <ul aria-label="Starter questions" className="mt-4 grid w-full grid-cols-2 gap-3 max-[600px]:grid-cols-1">
        {starters.map((starter) => (
          <li key={starter.key}>
            <button type="button" title={starter.question} onClick={() => onPick(starter.question)}
                    className={cn('group/start flex h-full w-full items-center gap-3 rounded-xl border border-border bg-card px-3.5 py-3 text-left shadow-xs',
                      'transition-[border-color,box-shadow] hover:border-primary/50 hover:shadow-md',
                      'focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/20 focus-visible:outline-none')}>
              <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary" aria-hidden="true">
                <starter.icon className="size-[18px]" strokeWidth={2} />
              </span>
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-sm font-semibold text-heading group-hover/start:text-primary">{starter.title}</span>
                <span className="truncate text-xs text-muted-foreground">{starter.question}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>}

      {mlQuestions.length > 0 && <div className="mt-5 flex w-full flex-col items-center gap-2" data-ml-questions="">
        <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          <Sparkles aria-hidden="true" className="size-3.5 text-primary" />Forecasts and ML results
        </div>
        <ul aria-label="ML questions" className="flex flex-wrap justify-center gap-2">
          {mlQuestions.map((question) => (
            <li key={question}>
              <button type="button" onClick={() => onPick(question)}
                      className={cn('rounded-full border border-border bg-card px-3 py-1.5 text-left text-[12.5px] font-medium text-heading',
                        'transition-colors hover:border-primary/50 hover:text-primary',
                        'focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-primary/20 focus-visible:outline-none')}>
                {question}
              </button>
            </li>
          ))}
        </ul>
      </div>}

      <div className="mt-5 text-center text-[11px] leading-normal text-faint">
        Enter to send · Shift+Enter for a new line · A month name means the sales month (21st to 20th) unless you
        say "calendar month".
      </div>
    </div>
  )
}
