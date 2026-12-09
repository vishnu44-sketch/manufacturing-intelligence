// System (/system, staff only; 23-Nov: moved here from Home, so Home shows a manager the business first): what the
// app is connected to (names and a green / red dot), the main tables with their records and dates, and how a
// question is answered step by step. Everything comes from one read-only call (/api/system, no AI call), asked
// again every minute while the page is open (a failed refresh keeps the last good check on screen). A part that
// cannot be read shows its own small message; "How it works" needs no data and is always there. A 403 (not staff)
// shows the same "no access" card as Users and Audit.
// Drawn with Tailwind + shadcn/ui; the shared pieces (the card grids, the section titles, the error box, the icon
// circles) are the Home page's (HomePage.tsx). The page's root has the class "ui-scope" (see src/tailwind.css).
import {
  BookOpenText, Bot, CalendarRange, ChartColumn, ChevronRight, ClipboardList, CodeXml, Database, FileText, type LucideIcon,
  MessageSquareText, Package, Plug, ReceiptText, ShieldCheck, Users, Warehouse,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { ApiError, AuthError, api, problemText } from '../api'
import type { HomeConnection, HomeTable, SystemData } from '../types'
import { NoAccess } from './common'
import { CAPTION, CardGrid, IconCircle, NOTE, PartError, Section } from './HomePage'

/** How often the page asks the server again (the connections are checked every minute). */
export const REFRESH_MS = 60000

// how a question is answered, step by step (what the Ask page shows while it works): the title, a short line
// shown under it, and the longer explanation (on hover, and read out by screen readers)
const FLOW: [LucideIcon, string, string, string][] = [
  [MessageSquareText, 'Your question', 'in plain English',
    'You type a question in plain English. A follow-up ("and last month?") is first written out in full, so it can be answered on its own.'],
  [BookOpenText, 'Find the notes', 'RAG in Qdrant',
    'RAG: the notes closest to the question (our tables, columns and rules) are found in Qdrant and given to the AI.'],
  [CodeXml, 'AI writes the SQL', 'one read-only SELECT',
    'The AI model (Groq) writes one read-only SELECT from the question and the notes.'],
  [ShieldCheck, 'SQL guard', 'our own check',
    'Our own check reads the SQL before it runs: one SELECT only, only the allowed tables, nothing that changes data.'],
  [Database, 'Read-only MySQL', 'ss_gold, 30 s limit',
    'The SQL runs on MySQL ss_gold with a read-only user and a 30 second limit.'],
  [ChartColumn, 'Answer, chart, Excel', 'ready to use',
    'The AI writes a short answer from the rows; you also get the table, a chart and an Excel download.'],
]

/** The time of a check in India time ("10:56 AM IST"); '' when the server sent no valid time. */
export function checkedText(iso: string | undefined): string {
  const at = iso ? new Date(iso) : null
  if (!at || Number.isNaN(at.getTime())) return ''
  const time = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: true })
    .format(at).toUpperCase()
  return `${time} IST`
}

// ------------------------------------------------------------------------------------------------ connections

function connectionIcon(key: string): LucideIcon {
  if (key === 'groq') return Bot
  if (key === 'docs') return BookOpenText
  if (key === 'pdfs') return FileText
  if (key === 'ss_gold' || key === 'app_db') return Database
  return Plug
}

/** A green dot that pulses gently (connected), or a red one. */
function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span aria-hidden="true" data-dot={ok ? 'ok' : 'down'} className="relative flex size-2.5 flex-none">
      {ok && <span className="absolute inset-0 animate-ping rounded-full bg-success opacity-50 [animation-duration:2.4s] motion-reduce:animate-none" />}
      <span className={cn('relative size-2.5 rounded-full', ok ? 'bg-success' : 'bg-destructive')} />
    </span>
  )
}

function Connections({ lines }: { lines: HomeConnection[] }) {
  return (
    <CardGrid list count={lines.length} most={5} className="gap-3" label="Connections" grid="connections">
      {lines.map((line) => (
        <li key={line.key} className="min-w-0">
          <Card className="flex h-full items-start gap-3 px-4 py-3.5" data-connection={line.key}>
            <IconCircle icon={connectionIcon(line.key)} tone={line.ok ? 'grey' : 'danger'} className="rounded-lg" />
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className="min-w-0 text-[13px] font-semibold text-heading [overflow-wrap:anywhere]">{line.name}</span>
                <StatusDot ok={line.ok} />
              </div>
              <div className="text-[11.5px] leading-snug text-muted-foreground [overflow-wrap:anywhere]">{line.what}</div>
              <div className={cn('mt-1 text-xs font-medium', line.ok ? 'text-success' : 'text-destructive')}>
                <span className="sr-only">{line.ok ? 'Connected: ' : 'Not connected: '}</span>{line.note}
              </div>
            </div>
          </Card>
        </li>
      ))}
    </CardGrid>
  )
}

// ------------------------------------------------------------------------------------------------ our data

function tableIcon(table: string): LucideIcon {
  const t = table.toLowerCase()
  if (t.includes('invoice')) return ReceiptText
  if (t.includes('customer')) return Users
  if (t.includes('order')) return ClipboardList
  if (t.includes('stock') || t.includes('inventory')) return Warehouse
  if (t.includes('product') || t.includes('item')) return Package
  return Database
}

function TableCard({ table, biggest }: { table: HomeTable; biggest: number }) {
  // the thin bar: this table's records against the biggest table's (only for the eye; the number says it)
  const share = biggest > 0 && table.rows > 0 ? Math.max(3, (table.rows / biggest) * 100) : 0
  return (
    <Card className="flex flex-col gap-2 px-4 py-3.5" data-table={table.table}>
      <div className="flex items-center gap-2.5">
        <IconCircle icon={tableIcon(table.table)} tone="blue" className="size-8 rounded-lg" />
        <div className="min-w-0 flex-1">
          <div className="text-[13.5px] font-semibold text-heading">{table.name}</div>
          <code className="block truncate bg-transparent! p-0! text-[10.5px]! text-muted-foreground">{table.table}</code>
        </div>
      </div>
      <div className="flex items-baseline gap-1.5">
        <span className="text-[19px] font-semibold text-heading tabular-nums">{table.rows_text}</span>
        <span className="text-xs text-muted-foreground">records</span>
      </div>
      <Progress value={share} aria-hidden="true" className="h-1.5" indicatorClassName="bg-info/70" />
      {table.from && (
        <div className="flex items-center gap-1.5 text-xs text-heading/80">
          <CalendarRange aria-hidden="true" className="size-3.5 flex-none text-muted-foreground" />
          <span>{table.from} to {table.to}</span>
        </div>
      )}
      <div className={NOTE}>{table.note}</div>
      {table.after_today && (
        <div className="rounded-md bg-warning-soft px-2 py-1 text-[11.5px] leading-snug text-warning">
          Has test rows dated after today - the numbers above stop at today.
        </div>
      )}
    </Card>
  )
}

// ------------------------------------------------------------------------------------------------ how it works

function HowItWorks({ model }: { model: string }) {
  const stack = ['Django', 'React', 'LangChain', 'LangGraph', 'Qdrant', 'FastEmbed', `Groq (${model || 'AI model'})`,
    'MCP server', 'ECharts', 'Tailwind + shadcn']
  // a phone / narrow screen: the steps go down, joined by a line on the left; a wide screen: across, joined by arrows
  return (
    <Card className="flex flex-col gap-5 px-5 py-5 max-[760px]:px-3.5">
      <ol className="flex flex-col min-[1100px]:flex-row" aria-label="How a question is answered">
        {FLOW.map(([Icon, step, detail, explain], i) => {
          const ends = i === 0 || i === FLOW.length - 1
          return (
            <li key={step} title={explain}
              className={cn('relative flex gap-3 pb-5 last:pb-0',
                'min-[1100px]:flex-1 min-[1100px]:flex-col min-[1100px]:items-center min-[1100px]:px-1.5 min-[1100px]:pb-0 min-[1100px]:text-center')}>
              {i < FLOW.length - 1 && (
                <span aria-hidden="true"
                  className={cn('absolute top-11 bottom-1 left-5 w-px bg-border',
                    'min-[1100px]:top-5 min-[1100px]:bottom-auto min-[1100px]:left-[calc(50%+28px)] min-[1100px]:right-[calc(-50%+28px)] min-[1100px]:h-px min-[1100px]:w-auto')}>
                  <ChevronRight className={cn('absolute -bottom-2 left-1/2 size-3.5 -translate-x-1/2 rotate-90 text-faint',
                    'min-[1100px]:-right-2 min-[1100px]:bottom-auto min-[1100px]:left-auto min-[1100px]:top-1/2 min-[1100px]:translate-x-0 min-[1100px]:-translate-y-1/2 min-[1100px]:rotate-0')} />
                </span>
              )}
              <span aria-hidden="true"
                className={cn('relative flex size-10 flex-none items-center justify-center rounded-full border',
                  ends ? 'border-primary/20 bg-primary-soft text-primary' : 'border-border bg-muted text-heading')}>
                <Icon className="size-[18px]" />
              </span>
              <div className="flex min-w-0 flex-col gap-0.5 pt-0.5 min-[1100px]:pt-2">
                <span className="text-[10.5px] font-semibold tracking-[.06em] text-faint uppercase">Step {i + 1}</span>
                <span className="text-[13px] leading-snug font-semibold text-heading">{step}</span>
                <span className="text-[11.5px] leading-snug text-muted-foreground">{detail}</span>
                <span className="sr-only">{explain}</span>
              </div>
            </li>
          )
        })}
      </ol>
      <Separator />
      <div>
        <div className={cn(CAPTION, 'mb-2')}>What we use</div>
        <ul className="flex flex-wrap gap-1.5" aria-label="What we use">
          {stack.map((name) => <li key={name}><Badge variant="outline" className="bg-muted px-2.5 py-1">{name}</Badge></li>)}
        </ul>
      </div>
    </Card>
  )
}

// ------------------------------------------------------------------------------------------------ the page

export default function SystemPage() {
  const [data, setData] = useState<SystemData | null>(null)
  const [error, setError] = useState('')
  const [forbidden, setForbidden] = useState(false)

  useEffect(() => {
    let gone = false
    let timer: number | undefined
    const load = () => {
      api.system()
        .then((reply) => { if (!gone) { setData(reply); setError('') } })
        .catch((err) => {
          if (gone || err instanceof AuthError) return
          if (err instanceof ApiError && err.status === 403) { setForbidden(true); window.clearInterval(timer); return }
          setError(problemText(err, "The system check can't be read right now."))
        })
    }
    load()
    timer = window.setInterval(load, REFRESH_MS)
    return () => { gone = true; window.clearInterval(timer) }
  }, [])

  if (forbidden) return <NoAccess />

  const loading = !data && !error
  const biggest = Math.max(0, ...(data?.tables ?? []).map((t) => t.rows || 0))
  const checked = checkedText(data?.checked_at)

  return (
    <div className="mi-system ui-scope flex min-w-0 flex-col gap-7">
      {/* a refresh that failed after a good one: the last check stays, with a small note above it */}
      {error && <PartError>{data ? `The last refresh failed - showing the check of ${checked || 'before'}. ${error}` : error}</PartError>}

      {/* 1. connections */}
      {(loading || data) && (
        <Section title="Connected" aside={checked ? `Checked every minute · last at ${checked}` : 'Checked every minute'}>
          {loading ? (
            <CardGrid count={5} most={5} className="gap-3">
              {Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-[76px] w-full rounded-xl" />)}
            </CardGrid>
          ) : data?.connections?.length ? <Connections lines={data.connections} />
            : <PartError>The connections can't be checked right now.{data?.connections_error ? ` ${data.connections_error}` : ''}</PartError>}
        </Section>
      )}

      {/* 2. our data */}
      {(loading || data) && (
        <Section title="Our data" aside="MySQL ss_gold, read-only">
          {loading ? (
            <CardGrid count={6} most={3} className="gap-3.5">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-32 w-full rounded-xl" />)}</CardGrid>
          ) : data?.tables_error ? (
            <PartError>The tables can't be read right now. {data.tables_error}</PartError>
          ) : (
            <CardGrid count={data?.tables?.length ?? 0} most={3} className="gap-3.5" grid="tables">
              {data?.tables?.map((table) => <TableCard key={table.table} table={table} biggest={biggest} />)}
            </CardGrid>
          )}
        </Section>
      )}

      {/* 3. how it works (no data needed) */}
      <Section title="How it works" aside="Every answer, step by step - point at a step for more">
        <HowItWorks model={data?.model ?? ''} />
      </Section>
    </div>
  )
}
