// 28-Dec (owner: every price in one place, in the database): the Part prices of the Cost Estimator (/cost/prices, staff) -
// all prices the costs use, by group: plain name, price and date; a click on one opens it to change it
// (PriceListPanel.tsx). ?q= is the search and ?group= the group to start with; ?group=bought:25 also opens that price ("Open in Part prices" beside a price of a pump). A working list,
// so rows and not charts; on a phone each row is a card.
import { Search } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { ApiError, AuthError, problemText } from '../api'
import { usePageHelpContext } from '../pageHelp'
import { type PriceGroup, type PriceListReply, type PriceListRow, priceListApi } from '../priceListApi'
import { NoAccess } from './common'
import { PumpBar } from './costPumpShared'
import { ErrorBox, paise } from './costShared'
import { dayOf } from './maintenanceData'
import PriceListPanel, { perUnit } from './PriceListPanel'

const GROUPS: PriceGroup[] = ['bought', 'material_rate', 'machine_rate']
const TAB = 'h-9 rounded-full border px-3.5 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring'

const keyOf = (row: PriceListRow) => `${row.group}|${row.id}`
/** The day of the price: the last change here, else the day it was read (not the day of a reading that is only to compare). */
const dateOf = (row: PriceListRow) => {
  const read = row.group !== 'machine_rate' && row.price === row.market_price
  const day = row.updated_at ?? (read ? row.read_on : row.price_date)
  return day ? dayOf(day) : ''
}

function Row({ row, onOpen }: { row: PriceListRow; onOpen: () => void }) {
  return (
    <li>
      <button type="button" onClick={onOpen} aria-haspopup="dialog" data-price-row={keyOf(row)}
        className="grid w-full cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1.5 border-t border-border px-4 py-2.5 text-left text-[13px] text-foreground transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring @min-[720px]:grid-cols-[minmax(0,1fr)_190px_100px]">
        <span className="min-w-0 [overflow-wrap:anywhere]">
          <span className="block font-medium text-heading">{row.plain_name}</span>
          {row.plain_note && <span className="block text-xs text-muted-foreground">{row.plain_note}</span>}
        </span>
        <span className="self-start text-right tabular-nums @min-[720px]:self-center">
          <b className="font-semibold whitespace-nowrap text-heading">{paise(row.price)}</b>{' '}
          <span className="block text-xs text-muted-foreground @min-[720px]:inline">{perUnit(row.unit)}</span>
        </span>
        <span className="col-start-2 text-right text-xs text-muted-foreground @min-[720px]:col-start-3">{dateOf(row)}</span>
      </button>
    </li>
  )
}

export default function PriceListPage({ q = '', start = '' }: { q?: string; start?: string }) {
  const [data, setData] = useState<PriceListReply | null>(null)
  const [error, setError] = useState('')
  const [forbidden, setForbidden] = useState(false)
  const [tries, setTries] = useState(0)
  const [startGroup, startId] = start.split(':')
  const [group, setGroup] = useState<PriceGroup | ''>(GROUPS.find((g) => g === startGroup) ?? '')
  const [search, setSearch] = useState(q)
  const [open, setOpen] = useState<PriceListRow | null>(null)

  useEffect(() => {
    let gone = false
    setError('')
    priceListApi.list()
      .then((reply) => {
        if (gone) return
        setData(reply)
        setOpen(reply.rows.find((r) => r.group === startGroup && String(r.id) === startId) ?? null)
      })
      .catch((err) => {
        if (gone || err instanceof AuthError) return
        if (err instanceof ApiError && err.status === 403) setForbidden(true)
        else setError(problemText(err, "The part prices can't be read right now."))
      })
    return () => { gone = true }
  }, [tries, startGroup, startId])
  const onRow = useCallback((row: PriceListRow) => setData((old) => old && ({
    ...old, rows: old.rows.map((r) => (keyOf(r) === keyOf(row) ? row : r)),
  })), [])

  const words = search.toLowerCase().split(/\s+/).filter(Boolean)
  const found = (data?.rows ?? []).filter((r) => {
    const text = `${r.plain_name} ${r.plain_note} ${r.name} ${r.specification}`.toLowerCase()
    return words.every((word) => text.includes(word))
  })
  const rows = found.filter((r) => !group || r.group === group)
  usePageHelpContext('cost', {
    title: 'Part prices', selection: search.trim() ? { search: search.trim() } : {},
    summary: (data?.groups ?? []).map((g) => `${g.name}: ${g.count}`),
  })

  if (forbidden) return <NoAccess />
  const tabs = [{ key: '' as const, name: 'All' }, ...(data?.groups ?? [])]
  return (
    <section aria-label="Part prices" className="ui-scope @container flex min-w-0 flex-col gap-4" data-price-list="">
      <PumpBar crumbs={[{ label: 'Cost Estimator', to: '/cost' }, { label: 'Part prices' }]} parent="/cost" />
      <p className="m-0 text-[13px] text-muted-foreground">
        The price of every part, material and machine hour. Change a price here and every pump's cost follows.
      </p>
      {error ? (
        <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>{error}</ErrorBox>
      ) : !data ? (
        <>
          <span className="sr-only" role="status">Loading…</span>
          <Skeleton className="h-9 w-full rounded-xl" />
          <Skeleton className="h-72 w-full rounded-xl" />
        </>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <div role="group" aria-label="Kind of price" className="flex min-w-0 flex-wrap gap-1.5">
              {tabs.map((t) => (
                <button key={t.key} type="button" aria-pressed={group === t.key} onClick={() => setGroup(t.key)}
                  className={cn(TAB, 'cursor-pointer', group === t.key ? 'border-primary bg-primary text-primary-foreground' : 'border-border bg-card text-foreground hover:bg-accent')}>
                  {t.name}
                </button>
              ))}
            </div>
            <div className="relative ml-auto w-full @min-[900px]:w-[280px]">
              <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input type="search" aria-label="Search the part prices" placeholder="Search a part or size" value={search}
                onChange={(e) => setSearch(e.target.value)} className="pl-8!" />
            </div>
          </div>
          <Card className="gap-0 overflow-hidden p-0">
            {rows.length ? data.groups.map((g) => {
              const own = rows.filter((r) => r.group === g.key)
              return own.length > 0 && (
                <section key={g.key} aria-label={g.name} data-price-group={g.key} className="[&+&]:border-t [&+&]:border-border">
                  <h2 className="m-0 bg-muted px-4 py-2 text-[12.5px] font-semibold text-heading">{g.name}</h2>
                  <ul className="m-0 list-none p-0" aria-label={g.name}>
                    {own.map((r) => <Row key={keyOf(r)} row={r} onOpen={() => setOpen(r)} />)}
                  </ul>
                </section>
              )
            }) : (
              <div className="flex flex-wrap items-center gap-3 px-4 py-4 text-[13px] text-muted-foreground">
                No price found.
                {data.rows.length > 0 && (
                  <Button type="button" variant="outline" size="xs" onClick={() => { setSearch(''); setGroup('') }}>Show all prices</Button>
                )}
              </div>
            )}
          </Card>
        </>
      )}
      {open && <PriceListPanel key={keyOf(open)} start={open} onRow={onRow} onClose={() => setOpen(null)} />}
    </section>
  )
}
