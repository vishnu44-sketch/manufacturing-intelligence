// 24-Dec: the one sentence and the "How to use" panel beside a page title (PageGuide.tsx, pageGuideTexts.ts): closed at
// first, open / Escape / click outside / x with the focus back on the button, the text of each page, short enough, no
// forbidden words - and every *name* of a button or field in the texts is really in that page's code.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ASHA, renderAt } from '../test/render'
import { useRouter } from '../router'
import PageGuide, { guideOf } from './PageGuide'
import Shell from './Shell'
import { type GuideKey, PAGE_GUIDES } from './pageGuideTexts'
import { PRICE_LABELS } from '../test/priceWords'

const SOURCES = import.meta.glob(['./Graph*.tsx', './graph*.ts', './Lifecycle*.tsx', './lifecycle*.ts*', './Maintenance*.tsx',
  './maintenance*.ts*', './Cost*.tsx', './cost*.ts*', './CutControl.tsx', '!./*.test.tsx'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const PREFIX: Record<GuideKey, RegExp> = {
  graph: /\/graph/i, lifecycle: /\/lifecycle/i, maintenance: /\/maintenance/i, cost: /\/cost/i, costPump: /\/(cost|CutControl)/i,
}
/** The page's code without its comments. */
const codeOf = (key: GuideKey) => Object.entries(SOURCES).filter(([file]) => PREFIX[key].test(file)).map(([, text]) => text).join('\n')
  .replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '')
// words the server sends, so not in the page's code: the machine types (ml/)
const FROM_SERVER = ['Turning centre', 'Machining Centre']

const KEYS = Object.keys(PAGE_GUIDES) as GuideKey[]
const ADDRESS: Record<GuideKey, string> = {
  graph: '/graph', lifecycle: '/lifecycle', maintenance: '/maintenance', cost: '/cost', costPump: '/cost/pump/3/parts',
}
const textsOf = (key: GuideKey) => {
  const g = PAGE_GUIDES[key]
  return [g.line, g.what, ...g.steps, ...(g.labels ? [g.labels.title, ...g.labels.items.flatMap((i) => [i.name, i.text])] : [])]
}
const button = () => screen.getByRole('button', { name: 'How to use' })
const panel = () => screen.queryByRole('dialog', { name: 'What is this?' })
const openIt = async () => { fireEvent.click(button()); return screen.findByRole('dialog', { name: 'What is this?' }) }

describe('PageGuide: the button and its panel', () => {
  it('is closed at first; the button opens it with the focus in it, a second click closes it', async () => {
    renderAt('/graph', <PageGuide />)
    expect(panel()).toBeNull()
    expect(button()).toHaveAttribute('aria-expanded', 'false')
    const box = await openIt()
    expect(box).toHaveFocus()
    expect(button()).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(button())
    await waitFor(() => expect(panel()).toBeNull())
  })

  it('Escape closes it and the focus goes back to the button', async () => {
    renderAt('/lifecycle', <PageGuide />)
    fireEvent.keyDown(await openIt(), { key: 'Escape' })
    await waitFor(() => expect(panel()).toBeNull())
    await waitFor(() => expect(button()).toHaveFocus())
  })

  it('its x closes it and the focus goes back to the button', async () => {
    renderAt('/cost', <PageGuide />)
    fireEvent.click(within(await openIt()).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(panel()).toBeNull())
    await waitFor(() => expect(button()).toHaveFocus())
  })

  it('a click outside closes it: the focus goes back to the button, but stays in a field that was clicked', async () => {
    renderAt('/maintenance', <><PageGuide /><p>Page</p><input aria-label="Field" /></>)
    await openIt()
    await act(() => new Promise((r) => setTimeout(r, 10))) // the panel listens a moment after it opens
    fireEvent.pointerDown(screen.getByText('Page'))
    fireEvent.click(screen.getByText('Page'))
    await waitFor(() => expect(panel()).toBeNull())
    await waitFor(() => expect(button()).toHaveFocus())

    await openIt()
    await act(() => new Promise((r) => setTimeout(r, 10)))
    const field = screen.getByLabelText('Field')
    fireEvent.pointerDown(field)
    act(() => field.focus())
    fireEvent.click(field)
    await waitFor(() => expect(panel()).toBeNull())
    await act(() => new Promise((r) => setTimeout(r, 10)))
    expect(field).toHaveFocus()
  })

  it('another page: closed again, with its own words', async () => {
    const Go = () => { const { navigate } = useRouter(); return <button type="button" onClick={() => navigate('/lifecycle')}>Go</button> }
    renderAt('/graph', <><PageGuide /><Go /></>)
    await openIt()
    fireEvent.click(screen.getByText('Go'))
    await waitFor(() => expect(panel()).toBeNull())
    expect(screen.getByText(PAGE_GUIDES.lifecycle.line)).toBeInTheDocument()
  })
})

describe('PageGuide: the texts', () => {
  it.each(KEYS)('%s: the sentence, the steps and the labels are shown', async (key) => {
    renderAt(ADDRESS[key], <PageGuide />)
    const guide = PAGE_GUIDES[key]
    expect(screen.getByText(guide.line)).toBeInTheDocument()
    const box = await openIt()
    expect(box).toHaveTextContent(guide.what)
    const steps = within(within(box).getByRole('list', { name: 'How to use it' })).getAllByRole('listitem')
    expect(steps).toHaveLength(guide.steps.length)
    guide.steps.forEach((step, i) => expect(steps[i]).toHaveTextContent(step.replaceAll('*', '')))
    for (const item of guide.labels?.items ?? []) expect(box).toHaveTextContent(`${item.name.replaceAll('*', '')}: ${item.text}`)
    expect(box.textContent).not.toContain('*')
  })

  it.each(KEYS)('%s: short, in simple words, without the forbidden ones', (key) => {
    const guide = PAGE_GUIDES[key]
    const all = textsOf(key).join(' ')
    expect(guide.line.split(/\s+/).length).toBeLessThanOrEqual(15)
    expect(guide.steps.length).toBeGreaterThanOrEqual(3)
    expect(guide.steps.length).toBeLessThanOrEqual(5)
    expect(all.split(/\s+/).length).toBeLessThanOrEqual(190)
    expect(all).not.toMatch(/\b(demo|synthetic|sample data|generated|real data|SQL|API|node|edge|parser|database|model run)\b/i)
    expect(all).not.toMatch(PRICE_LABELS)
    if (key !== 'lifecycle') expect(all).not.toMatch(/\bsimulated\b/i)
  })

  it.each(KEYS)('%s: every button and field it names is in the page', (key) => {
    const code = codeOf(key)
    const names = textsOf(key).flatMap((text) => [...text.matchAll(/\*([^*]+)\*/g)].map((m) => m[1]))
    expect(names.length).toBeGreaterThan(3)
    expect(names.filter((name) => !FROM_SERVER.includes(name) && !code.includes(name))).toEqual([])
  })
})

describe('PageGuide: its place', () => {
  it('is in the title row of the frame, only on the pages with a guide', () => {
    renderAt('/cost', <Shell me={ASHA} title="Cost Estimator" active="cost" onSignOut={() => {}}><p>Page</p></Shell>)
    const row = document.querySelector('.mi-shell-title') as HTMLElement
    expect(within(row).getByRole('heading', { name: 'Cost Estimator' })).toBeInTheDocument()
    expect(row).toContainElement(button())
    expect(panel()).toBeNull()
  })

  it('nothing on the other pages', () => {
    renderAt('/history', <Shell me={ASHA} title="History" active="history" onSignOut={() => {}}><p>Page</p></Shell>)
    expect(screen.queryByRole('button', { name: 'How to use' })).toBeNull()
    expect(guideOf('mldashboard')).toBeNull()
  })
})
