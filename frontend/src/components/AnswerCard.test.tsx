// The answer card: an answered data question shows its SQL (folded), its rows and the Excel link;
// a documents answer shows its PDF pages (📄) and no SQL, rows or Excel; an old saved memory shows its chip only;
// a general answer (not about the company) shows its chip, a "not from company data" label and its lists.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, onTestFinished, vi } from 'vitest'
import { CATEGORY_SALE_TYPE, OWN_VALUE_COLUMNS } from '../charts/testRows'
import { charts, lastChart } from '../test/fakeEcharts'
import { callsTo, fakeFetch } from '../test/fakeFetch'
import { renderAt } from '../test/render'
import type { Card } from '../types'
import AnswerCard, { forgetForecastCategories, forgetSalesCategories } from './AnswerCard'

// jsdom has no canvas: ECharts is a fake that keeps the option it would draw
vi.mock('../charts/echarts', () => import('../test/fakeEcharts'))
vi.mock('../charts/echartsAi', () => ({}))
afterEach(() => { charts.length = 0 })

const SQL = 'SELECT customer_name, SUM(net_taxable_value) AS invoice_value_inr FROM fact_invoice_lines GROUP BY 1'

const OK: Card = {
  id: 7, text: 'Top 5 customers by invoice value?', status: 'ok',
  answer: 'Aurora Fluid Power Limited had the highest invoice value.',
  understood_as: '', backup_model: '', token_notice: '',
  time_steps: [{ label: 'Write the SQL (AI)', secs: 1.234, note: '' }, { label: 'Run the SQL on MySQL', secs: 0.05, note: '' }],
  sql: SQL, sources: [{ kind: 'example', heading: 'Q: Top customers' }, { kind: 'rule', heading: 'sales month' }],
  secs: 1.5, tries: 1, row_count: 2, has_rows: true,
  rows_url: '/api/questions/7/rows', excel_url: '/api/questions/7/excel',
  created_at: '2026-11-03T10:15:00+05:30', created_text: '03 Nov 2026 10:15 AM', edited: false,
}

const DOCS: Card = {
  ...OK, id: 8, text: 'What does the quality manual say about audits?', status: 'docs',
  answer: 'Audits are made twice a year.', sql: '', has_rows: false, rows_url: '', excel_url: '', row_count: null,
  sources: [{ kind: 'pdf', heading: 'Quality manual, page 4' }],
}

const MEMORY: Card = {
  ...OK, id: 9, text: 'Remember that I only work with export sales', status: 'memory',
  answer: 'Memory updated - I will remember: "I only work with export sales". You can see or delete it on the Memory page.',
  sql: '', has_rows: false, rows_url: '', excel_url: '', row_count: null, sources: [], time_steps: [], tries: 0, secs: 0.02,
}

// a question not about the company: the AI's own answer, with paragraphs, a "- " list and a "1. " list
const GENERAL: Card = {
  ...OK, id: 10, text: 'What is GST?', status: 'general',
  answer: 'GST is the Goods and Services Tax of India.\n\nIt has a few rates:\n- 5% on basics\n- 18% on most services\n\n'
    + '1. Register\n2. File returns\n\nAsk me about your own sales any time.',
  sql: '', has_rows: false, rows_url: '', excel_url: '', row_count: null, sources: [], secs: 0.9,
  time_steps: [{ label: 'Answer the question (AI)', secs: 0.9, note: '' }],
}

const ROWS = {
  headers: [{ name: 'customer_name', num: false }, { name: 'invoice_value_inr', num: true }],
  rows: [[{ text: 'Aurora Fluid Power Limited', num: false }, { text: '1,730,000.00', num: true }],
         [{ text: 'Meridian Hydraulics Limited', num: false }, { text: '747,750.00', num: true }]],
  row_count: 2, truncated: false, rows_error: '',
}

describe('AnswerCard', () => {
  // the chart is lazy-loaded: load it once up front, so the first chart test does not time out on it
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)

  it('shows an answered card with its SQL toggle, rows table and Excel link', async () => {
    const fetch = fakeFetch({ '/api/questions/7/rows': { body: ROWS } })

    const { container } = render(<AnswerCard card={OK} autoRows />)

    expect(screen.getByText('ANSWERED')).toBeInTheDocument()
    expect(screen.getByText(OK.answer)).toBeInTheDocument()
    const sqlToggle = screen.getByText('Show SQL')
    expect(sqlToggle.tagName).toBe('SUMMARY')                       // folded
    expect(container.querySelector('pre.sql')).toHaveTextContent('FROM fact_invoice_lines')
    expect(screen.getByText('Time taken: 1.5 s')).toBeInTheDocument()
    expect(screen.getByText('Sources used (2)')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Download Excel' })).toHaveAttribute('href', '/api/questions/7/excel')

    // names + amounts fit a chart: the chart comes first (0 AI tokens), the table is one click away
    expect(await screen.findByRole('img', { name: /bar chart/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Table' }))
    expect(await screen.findByText('1,730,000.00')).toHaveClass('num') // rows from the API, right-aligned
    expect(screen.getByText('Meridian Hydraulics Limited')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show chart' }))  // and back to the chart
    expect(await screen.findByRole('img', { name: /bar chart/i })).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledTimes(1)                             // the rows are loaded once
    expect(fetch.mock.calls[0][0]).toBe('/api/questions/7/rows')
    expect(fetch.mock.calls[0][1]).toMatchObject({ credentials: 'include' })
  })

  it('loads the rows of an older answer only on "Show rows"', async () => {
    const fetch = fakeFetch({ '/api/questions/7/rows': { body: ROWS } })

    render(<AnswerCard card={OK} />)

    expect(fetch).not.toHaveBeenCalled()
    expect(screen.getByText(/2 rows/)).toBeInTheDocument()            // the saved row count
    fireEvent.click(screen.getByRole('button', { name: 'Show rows' }))
    expect(await screen.findByRole('img', { name: /bar chart/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Table' }))
    expect(await screen.findByText('Aurora Fluid Power Limited')).toBeInTheDocument()
  })

  it('shows the table straight away when the rows do not fit a chart', async () => {
    const ONE_ROW = { ...ROWS, rows: ROWS.rows.slice(0, 1), row_count: 1 }   // one number: no chart
    fakeFetch({ '/api/questions/7/rows': { body: ONE_ROW } })

    render(<AnswerCard card={OK} autoRows />)

    expect(await screen.findByText('1,730,000.00')).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /chart/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show chart' })).not.toBeInTheDocument()
  })

  it('draws monthly sales as a line chart', async () => {
    const MONTHS = {
      headers: [{ name: 'sales_month', num: false }, { name: 'net_sales_inr', num: true }],
      rows: [['Jan 2026', '13,356,235.00'], ['Feb 2026', '9,032,845.00'], ['Mar 2026', '8,938,405.00']]
        .map(([month, value]) => [{ text: month, num: false }, { text: value, num: true }]),
      row_count: 3, truncated: false, rows_error: '',
    }
    fakeFetch({ '/api/questions/7/rows': { body: MONTHS } })

    render(<AnswerCard card={OK} autoRows />)

    expect(await screen.findByRole('img', { name: /line chart/i })).toBeInTheDocument()
  })

  it('shows a documents card with its PDF pages and no SQL, rows or Excel', () => {
    const fetch = fakeFetch({})

    render(<AnswerCard card={DOCS} autoRows />)

    expect(screen.getByText('FROM DOCUMENTS')).toBeInTheDocument()
    expect(screen.getByText(/📄 Quality manual, page 4/)).toBeInTheDocument()
    expect(screen.queryByText('Show SQL')).not.toBeInTheDocument()
    expect(screen.queryByText('Download Excel')).not.toBeInTheDocument()
    expect(screen.queryByText('Show rows')).not.toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('shows an old saved memory (19-Nov: the feature was removed) with its chip only: no Memory page link, no SQL, rows or Excel', () => {
    const fetch = fakeFetch({})

    renderAt('/c/3', <AnswerCard card={MEMORY} autoRows />)

    expect(screen.getByText('MEMORY UPDATED')).toHaveClass('chip', 'ok')
    expect(screen.getByText(MEMORY.answer)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Memory page/ })).not.toBeInTheDocument()
    expect(screen.queryByText('Show SQL')).not.toBeInTheDocument()
    expect(screen.queryByText('Download Excel')).not.toBeInTheDocument()
    expect(screen.queryByText('Show rows')).not.toBeInTheDocument()
    expect(screen.queryByText(/Time taken/)).not.toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('shows a general answer with its chip, the "not from company data" label, its paragraphs and lists, and no SQL, rows or Excel', () => {
    const fetch = fakeFetch({})

    const { container } = render(<AnswerCard card={GENERAL} autoRows staff />)

    expect(screen.getByText('GENERAL ANSWER')).toHaveClass('chip', 'info')
    expect(screen.getByText('General answer – not from company data')).toBeInTheDocument()
    // two paragraphs, a bulleted list of 2 and a numbered list of 2 (starting at 1)
    const paragraphs = container.querySelectorAll('p')
    expect([...paragraphs].map((p) => p.textContent)).toEqual([
      'GST is the Goods and Services Tax of India.',
      'It has a few rates:',
      'Ask me about your own sales any time.',
    ])
    expect([...container.querySelectorAll('ul li')].map((li) => li.textContent)).toEqual(['5% on basics', '18% on most services'])
    const numbered = container.querySelector('ol')
    expect(numbered).toHaveAttribute('start', '1')
    expect([...numbered!.querySelectorAll('li')].map((li) => li.textContent)).toEqual(['Register', 'File returns'])
    expect(screen.queryByText('Show SQL')).not.toBeInTheDocument()
    expect(screen.queryByText('Download Excel')).not.toBeInTheDocument()
    expect(screen.queryByText('Show rows')).not.toBeInTheDocument()
    expect(screen.queryByRole('columnheader')).not.toBeInTheDocument() // no rows table (only the folded "Time taken")
    expect(screen.getByText('Time taken: 0.9 s')).toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('shows a general answer as text only: no HTML from the answer, and no rows even if the card says it has some', () => {
    const fetch = fakeFetch({})

    const { container } = render(<AnswerCard card={{ ...GENERAL, answer: '<b>bold</b> <img src=x onerror=alert(1)>',
      has_rows: true, sql: 'SELECT 1', excel_url: '/api/questions/10/excel' }} autoRows staff />)

    expect(screen.getByText('<b>bold</b> <img src=x onerror=alert(1)>')).toBeInTheDocument()
    expect(container.querySelector('b, img')).toBeNull()
    expect(screen.queryByText('Show SQL')).not.toBeInTheDocument()
    expect(screen.queryByText('Download Excel')).not.toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })

  it('still shows a refused card with its old chip and no label', () => {
    fakeFetch({})

    render(<AnswerCard card={{ ...GENERAL, status: 'refused', answer: 'I can only read data, not delete it.' }} />)

    expect(screen.getByText('NOT A COMPANY DATA QUESTION')).toHaveClass('chip', 'skip')
    expect(screen.getByText('I can only read data, not delete it.')).toBeInTheDocument()
    expect(screen.queryByText(/General answer/)).not.toBeInTheDocument()
  })

  // 23-Nov: an ML question asked in the Assistant was not answered there (status 'to_ml'). 09-Dec: no new answer gets
  // it (the Assistant answers ML questions); an old saved one asks again here
  const TO_ML: Card = {
    ...OK, id: 11, text: 'how many coolant pumps will be sold in next 6 months', status: 'to_ml',
    answer: 'This is a machine-learning question (sales forecast). Please ask it in ML Insights, where the answers come '
      + 'from the ML models.',
    sql: '', has_rows: false, rows_url: '', excel_url: '', row_count: null, sources: [], secs: 1.2,
    time_steps: [{ label: 'Write the SQL (AI)', secs: 1.1, note: '' }],
  }

  it('shows an old ML question of the Assistant with its chip, the saved answer and the "Ask again here" button', () => {
    const fetch = fakeFetch({})

    renderAt('/c/3', <AnswerCard card={{ ...TO_ML, has_rows: true, sql: 'SELECT 1' }} autoRows staff />)

    expect(screen.getByText('ML QUESTION')).toHaveClass('chip', 'info')
    expect(screen.queryByText(/ASK IN ML INSIGHTS/)).not.toBeInTheDocument()
    expect(screen.getByText(/This is a machine-learning question \(sales forecast\)\./)).toBeInTheDocument() // as saved
    expect(screen.getByText('The Assistant answers forecast and other ML questions now.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Ask in ML Insights' })).not.toBeInTheDocument()
    const button = screen.getByRole('link', { name: 'Ask again here' })
    expect(button).toHaveAttribute('href', '/new?ask=how%20many%20coolant%20pumps%20will%20be%20sold%20in%20next%206%20months')
    // no SQL, rows or Excel (even if a card said it had them)
    expect(screen.queryByText('Show SQL')).not.toBeInTheDocument()
    expect(screen.queryByText('Download Excel')).not.toBeInTheDocument()
    expect(screen.queryByText('Show rows')).not.toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()

    fireEvent.click(button) // the Assistant in the app (no page load): a new chat that asks the question once
    expect(window.location.pathname).toBe('/new')
    expect(new URLSearchParams(window.location.search).get('ask')).toBe(TO_ML.text)
  })

  it('asks the full question of a follow-up again', () => {
    fakeFetch({})

    renderAt('/c/3', <AnswerCard card={{ ...TO_ML, text: 'and for next quarter?',
      understood_as: 'What will our sales be in the next quarter?' }} />)

    expect(screen.getByRole('link', { name: 'Ask again here' }))
      .toHaveAttribute('href', '/new?ask=What%20will%20our%20sales%20be%20in%20the%20next%20quarter%3F')
  })

  it('shows no "Ask again here" button on other answers', () => {
    fakeFetch({})

    render(<AnswerCard card={GENERAL} />)

    expect(screen.queryByRole('link', { name: 'Ask again here' })).not.toBeInTheDocument()
  })

  it('shows the backup-model note and the friendly rows error', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: { ...ROWS, rows: [], rows_error: 'The rows could not be loaded again: MySQL is down' } } })

    render(<AnswerCard card={{ ...OK, backup_model: 'qwen/qwen3.8-27b' }} autoRows />)

    expect(screen.getByText(/Answered by the backup model \(qwen\/qwen3.8-27b\)/)).toBeInTheDocument()
    expect(await screen.findByText(/could not be loaded again/)).toHaveClass('errbox')
  })

  it('says which model answered and why when it was not the first one (18-Nov)', () => {
    fakeFetch({})
    render(<AnswerCard card={{ ...OK, has_rows: false, model_label: 'Groq gpt-oss-120b (2nd key)', model_note: "Groq's daily limit on the first key was reached" }} />)
    const line = document.querySelector('[data-model-line]')
    expect(line).toHaveTextContent("Answered by Groq gpt-oss-120b (2nd key) - Groq's daily limit on the first key was reached.")
    expect(line?.querySelector('svg')).not.toBeNull()   // the info icon
    expect(screen.queryByText(/Answered by the backup model/)).not.toBeInTheDocument()
  })

  it('the new line wins over the old backup sentence; nothing when the first model answered', () => {
    fakeFetch({})
    const { unmount } = render(<AnswerCard card={{ ...OK, has_rows: false, backup_model: 'qwen/qwen3.8-27b',
                                                   model_label: 'Groq backup', model_note: 'chosen by you.' }} />)
    expect(document.querySelector('[data-model-line]')).toHaveTextContent('Answered by Groq backup - chosen by you.')
    expect(screen.queryByText(/Answered by the backup model/)).not.toBeInTheDocument()
    unmount()

    render(<AnswerCard card={{ ...OK, has_rows: false, model_label: 'Groq main', model_note: '' }} />)
    expect(screen.queryByText(/Answered by/)).not.toBeInTheDocument()
  })
})

describe('AnswerCard chart wish', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)

  it('draws the kind the question asks for ("give me that bar chart")', async () => {
    const MONTHS = {
      headers: [{ name: 'sales_month', num: false }, { name: 'net_sales_inr', num: true }],
      rows: [['Jan 2026', '13,356,235.00'], ['Feb 2026', '9,032,845.00'], ['Mar 2026', '8,938,405.00']]
        .map(([month, value]) => [{ text: month, num: false }, { text: value, num: true }]),
      row_count: 3, truncated: false, rows_error: '',
    }
    fakeFetch({ '/api/questions/7/rows': { body: MONTHS } })

    render(<AnswerCard card={{ ...OK, text: 'above questions give me that bar chart now',
      understood_as: 'Show a bar chart of sales amount for each month.' }} autoRows />)

    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()   // not the line
    expect(screen.queryByText(/no chart can be drawn|can't be drawn as a chart/)).not.toBeInTheDocument()
  })

  // 05-Nov: "for that above answer create one line chart" got 1 row - the chart was silently missing
  it('says why there is no chart when a chart was asked for and only 1 row came back', async () => {
    const ONE_ROW = { ...ROWS, rows: ROWS.rows.slice(0, 1), row_count: 1 }
    fakeFetch({ '/api/questions/7/rows': { body: ONE_ROW } })

    render(<AnswerCard card={{ ...OK, text: 'for that above answer create one line chart' }} autoRows />)

    expect(await screen.findByText('Only 1 row, so no chart can be drawn.')).toHaveClass('text-muted-foreground')
    expect(screen.getByText('1,730,000.00')).toBeInTheDocument()                   // the table is still there
    expect(screen.queryByRole('img', { name: /chart/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show chart' })).not.toBeInTheDocument()
  })

  it('says the answer cannot be drawn when its rows fit no chart', async () => {
    const NAMES = {
      headers: [{ name: 'customer_name', num: false }, { name: 'city', num: false }],
      rows: [['Aurora Fluid Power Limited', 'Pune'], ['Meridian Hydraulics Limited', 'Chennai']]
        .map((row) => row.map((text) => ({ text, num: false }))),
      row_count: 2, truncated: false, rows_error: '',
    }
    fakeFetch({ '/api/questions/7/rows': { body: NAMES } })

    render(<AnswerCard card={{ ...OK, text: 'customers and their cities', understood_as: 'Customers and cities as a bar chart' }}
      autoRows />)

    expect(await screen.findByText("This answer can't be drawn as a chart.")).toBeInTheDocument()
    expect(screen.getByText('Pune')).toBeInTheDocument()
  })

  it('draws one chart per series when each series has its own value column (no "cannot be drawn" note)', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: { ...OWN_VALUE_COLUMNS, row_count: 16, truncated: false, rows_error: '' } } })
    const text = 'Create 2 line charts: one for last 6 months sales and another for last month day-wise sales'
    render(<AnswerCard card={{ ...OK, text, chart_kind: 'line' }} autoRows />)

    expect(await screen.findByRole('group', { name: '2 charts, one per series' })).toBeInTheDocument()
    expect(screen.queryByText(/no chart can be drawn|can't be drawn as a chart/)).not.toBeInTheDocument()
    expect(charts.filter((c) => !c.disposed).map((c) => c.option!.xAxis.data.length)).toEqual([6, 10])
  })

  it('adds no note when no chart was asked for, or when the AI can draw the chart', async () => {
    const ONE_ROW = { ...ROWS, rows: ROWS.rows.slice(0, 1), row_count: 1 }
    fakeFetch({ '/api/questions/7/rows': { body: ONE_ROW } })

    const { unmount } = render(<AnswerCard card={{ ...OK, text: 'Invoice value of Aurora in Oct 2026' }} autoRows />)
    expect(await screen.findByText('1,730,000.00')).toBeInTheDocument()
    expect(screen.queryByText(/no chart can be drawn|can't be drawn as a chart/)).not.toBeInTheDocument()
    unmount()

    render(<AnswerCard card={{ ...OK, text: 'Invoice value as a gauge chart' }} autoRows />)
    expect(await screen.findByRole('button', { name: 'Make this chart with AI' })).toBeInTheDocument()
    expect(screen.queryByText(/no chart can be drawn|can't be drawn as a chart/)).not.toBeInTheDocument()
  })
})

// 17-Nov: "can you create plot bar chat last 6 months sales" drew a line - now the AI names the kind (chart_kind)
const SIX_MONTHS = {
  headers: [{ name: 'sales_month', num: false }, { name: 'net_sales_inr', num: true }],
  rows: [['Jun 2026', '205,330,410.00'], ['Jul 2026', '240,118,900.75'], ['Aug 2026', '260,700,001.00'],
    ['Sep 2026', '255,980,450.00'], ['Oct 2026', '290,442,120.30'], ['Nov 2026', '310,005,600.00']]
    .map(([month, value]) => [{ text: month, num: false }, { text: value, num: true }]),
  row_count: 6, truncated: false, rows_error: '',
}

describe('AnswerCard chart kind from the AI (chart_kind)', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)

  it('draws the 17-Nov question as bars when the AI names "bar"', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: SIX_MONTHS } })

    render(<AnswerCard card={{ ...OK, text: 'can you create plot bar chat last 6 months sales',
      understood_as: 'Net sales for each of the last 6 sales months.', chart_kind: 'bar' }} autoRows />)

    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()   // not the line
    await waitFor(() => expect(lastChart()?.types()).toEqual(['bar']))
  })

  it('lets chart_kind win over the words', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: SIX_MONTHS } })

    render(<AnswerCard card={{ ...OK, text: 'last 6 months sales as a line chart', chart_kind: 'bar' }} autoRows />)

    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()
  })

  it('falls back to the words for an unknown or missing chart_kind', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: SIX_MONTHS } })

    const { unmount } = render(<AnswerCard card={{ ...OK, text: 'last 6 months sales as a bar chart', chart_kind: 'gizmo' }}
      autoRows />)
    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()
    unmount()

    // an older server sends no chart_kind: the words, as before (and no words: the best kind, a line for months)
    const { unmount: unmount2 } = render(<AnswerCard card={{ ...OK, text: 'last 6 months sales as a bar chart' }} autoRows />)
    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()
    unmount2()
    render(<AnswerCard card={{ ...OK, text: 'last 6 months sales', chart_kind: '' }} autoRows />)
    expect(await screen.findByRole('img', { name: /^Line chart/ })).toBeInTheDocument()
  })

  it('draws a chart that fits when the rows cannot show the named kind', async () => {
    const WITH_MINUS = {
      ...ROWS, row_count: 3,
      rows: [['Aurora', '1,000.00'], ['Meridian', '-250.00'], ['Lotus', '500.00']]
        .map(([name, value]) => [{ text: name, num: false }, { text: value, num: true }]),
    }
    fakeFetch({ '/api/questions/7/rows': { body: WITH_MINUS } })

    render(<AnswerCard card={{ ...OK, text: 'net sales by customer', chart_kind: 'pie' }} autoRows />)

    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()
    expect(screen.getByText('A donut needs up to 12 positive parts of one amount - showing bars.')).toBeInTheDocument()
  })

  it('says why there is no chart when the AI named a kind and only 1 row came back', async () => {
    const ONE_ROW = { ...ROWS, rows: ROWS.rows.slice(0, 1), row_count: 1 }
    fakeFetch({ '/api/questions/7/rows': { body: ONE_ROW } })

    render(<AnswerCard card={{ ...OK, text: 'Invoice value of Aurora in Oct 2026', chart_kind: 'bar' }} autoRows />)

    expect(await screen.findByText('Only 1 row, so no chart can be drawn.')).toBeInTheDocument()
    expect(screen.getByText('1,730,000.00')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Make this chart with AI' })).not.toBeInTheDocument()
  })

  it('adds no note for an unknown chart_kind or a question that only says "chat"', async () => {
    const ONE_ROW = { ...ROWS, rows: ROWS.rows.slice(0, 1), row_count: 1 }
    fakeFetch({ '/api/questions/7/rows': { body: ONE_ROW } })

    render(<AnswerCard card={{ ...OK, text: 'in this chat, invoice value of Aurora in Oct 2026', chart_kind: 'gizmo' }}
      autoRows />)

    expect(await screen.findByText('1,730,000.00')).toBeInTheDocument()
    expect(screen.queryByText(/no chart can be drawn|can't be drawn as a chart/)).not.toBeInTheDocument()
  })
})

// 19-Nov: the AI decides for every answer whether a chart helps ("CHART: none" -> chart_kind 'none')
describe('AnswerCard chart or table first (the AI decides)', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)

  it("shows the table first for chart_kind 'none', with the Chart switch still there", async () => {
    fakeFetch({ '/api/questions/7/rows': { body: SIX_MONTHS } })

    render(<AnswerCard card={{ ...OK, text: 'net sales of the last 6 sales months', chart_kind: 'none' }} autoRows />)

    expect(await screen.findByText('310,005,600.00')).toBeInTheDocument()      // the table
    expect(screen.queryByRole('img', { name: /chart/i })).not.toBeInTheDocument()
    expect(screen.queryByText(/no chart can be drawn|can't be drawn as a chart/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show chart' }))         // the user can still switch
    expect(await screen.findByRole('img', { name: /^Line chart/ })).toBeInTheDocument()
  })

  it("has no Chart switch and no note for chart_kind 'none' when the rows fit no chart", async () => {
    fakeFetch({ '/api/questions/7/rows': { body: { ...ROWS, rows: ROWS.rows.slice(0, 1), row_count: 1 } } })

    render(<AnswerCard card={{ ...OK, text: 'Invoice value of Aurora in Oct 2026', chart_kind: 'none' }} autoRows />)

    expect(await screen.findByText('1,730,000.00')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show chart' })).not.toBeInTheDocument()
    expect(screen.queryByText(/no chart can be drawn|can't be drawn as a chart/)).not.toBeInTheDocument()
  })

  it('shows the chart first, of that kind, when the AI names one', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: SIX_MONTHS } })

    render(<AnswerCard card={{ ...OK, text: 'net sales of the last 6 sales months', chart_kind: 'column' }} autoRows />)

    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()
    expect(screen.queryByText('310,005,600.00')).not.toBeInTheDocument()
  })

  it("keeps the old rules for '' (an older answer): a chart first when the rows fit one", async () => {
    fakeFetch({ '/api/questions/7/rows': { body: SIX_MONTHS } })

    render(<AnswerCard card={{ ...OK, text: 'net sales of the last 6 sales months', chart_kind: '' }} autoRows />)

    expect(await screen.findByRole('img', { name: /^Line chart/ })).toBeInTheDocument()
  })

  it("follows a card that gets chart_kind 'none' after it was first shown (the streamed answer)", async () => {
    fakeFetch({ '/api/questions/7/rows': { body: SIX_MONTHS } })
    const card = { ...OK, text: 'net sales of the last 6 sales months' }

    const { rerender } = render(<AnswerCard card={card} autoRows />)
    expect(await screen.findByRole('img', { name: /^Line chart/ })).toBeInTheDocument()
    rerender(<AnswerCard card={{ ...card, chart_kind: 'none' }} autoRows />)

    expect(await screen.findByText('310,005,600.00')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show chart' })).toBeInTheDocument()
  })
})

// the real answer "net sales by product category and sale type": 2 labels + an amount
const PIVOT_ROWS = { ...CATEGORY_SALE_TYPE, row_count: 17, truncated: false, rows_error: '' }
const PIVOT: Card = { ...OK, text: 'Net sales by product category and sale type', understood_as: '' }

describe('AnswerCard pivot', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)

  it('draws the 2-label rows as stacked bars, one series per sale type', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: PIVOT_ROWS } })

    render(<AnswerCard card={PIVOT} autoRows />)

    expect(await screen.findByRole('img', { name: /^Stacked bar chart of net_sales_inr by product_category and sale_type/ }))
      .toBeInTheDocument()
    expect(lastChart().types()).toEqual(['bar', 'bar']) // Domestic, Export: Service was only in Not classified
    expect(screen.queryByRole('button', { name: 'Make this chart with AI' })).not.toBeInTheDocument() // no AI needed
    // Not classified is hidden from the chart only: the answer and the table keep it
    expect(screen.getByText(/Not classified \(398 Cr, 97% of the total\) is hidden so the other categories can be compared/))
      .toBeInTheDocument()
    expect(screen.getByText(PIVOT.answer)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Table' }))
    expect(await screen.findByText('3,314,096,846.50')).toBeInTheDocument()
    expect(screen.getAllByRole('cell', { name: 'Not classified' })).toHaveLength(3) // Domestic, Export, Service
    expect(screen.getByText('871,750.00')).toBeInTheDocument()
  })

  it('"as a treemap" draws a treemap', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: PIVOT_ROWS } })

    render(<AnswerCard card={{ ...PIVOT, text: 'Show net sales by product category and sale type as a Treemap' }} autoRows />)

    expect(await screen.findByRole('img', { name: /^Treemap of net_sales_inr by product_category and sale_type, 7 boxes/ }))
      .toBeInTheDocument()
    await waitFor(() => expect(lastChart()?.types()).toEqual(['treemap'])) // the lazy chart may draw a moment later
  })
})

const SANKEY_OPTION = {
  series: [{ type: 'sankey', data: [{ name: 'Domestic' }, { name: 'GCI' }],
    links: [{ source: 'Domestic', target: 'GCI', value: 14952355 }] }],
  tooltip: { trigger: 'item' },
}

describe('AnswerCard AI chart', () => {
  beforeAll(async () => { await import('../charts/AnswerChart'); await import('../charts/AiChart') }, 30_000)

  it('offers "Make this chart with AI" for a chart the app cannot draw, and draws the AI\'s option', async () => {
    const fetch = fakeFetch({
      '/api/questions/7/rows': { body: PIVOT_ROWS },
      '/api/questions/7/chart': { body: { option: SANKEY_OPTION, tokens: 1234, model: 'openai/gpt-oss-120b', recorded: true } },
    })

    render(<AnswerCard card={{ ...PIVOT, text: 'Net sales from sale type to product category as a sankey' }} autoRows />)

    // the built-in chart is drawn too (0 tokens); the AI is asked only on a click
    expect(await screen.findByRole('img', { name: /^Stacked bar chart/ })).toBeInTheDocument()
    expect(screen.getByText(/A sankey diagram is not one of the built-in charts/)).toBeInTheDocument()
    expect(callsTo(fetch, '/api/questions/7/chart')).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Make this chart with AI' }))

    expect(await screen.findByRole('img', { name: "A sankey diagram made by the AI from the answer's rows." })).toBeInTheDocument()
    expect(callsTo(fetch, '/api/questions/7/chart')).toEqual([{ kind: 'sankey diagram' }])
    const call = fetch.mock.calls.find(([url]) => url === '/api/questions/7/chart')
    expect(call?.[1]).toMatchObject({ method: 'POST', credentials: 'include' })
    expect((call?.[1]?.headers as Record<string, string>)['X-CSRFToken']).toBeDefined()
    const ai = charts.find((chart) => chart.types().includes('sankey'))
    expect(ai?.option?.tooltip).toMatchObject({ trigger: 'item', renderMode: 'richText', confine: true }) // plus the theme's colours
    expect(screen.getByText(/1,234 AI tokens \(added to this question's tokens\)/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Make this chart with AI' })).not.toBeInTheDocument()
  })

  it('shows a friendly message when the AI chart cannot be made, and the rows stay', async () => {
    fakeFetch({
      '/api/questions/7/rows': { body: ROWS },
      '/api/questions/7/chart': { status: 503, body: { detail: 'The AI service is busy right now (rate limit). Please wait a minute and ask again.' } },
    })

    render(<AnswerCard card={{ ...OK, text: 'Top customers as a box plot' }} autoRows />)

    fireEvent.click(await screen.findByRole('button', { name: 'Make this chart with AI' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The AI service is busy right now')
    expect(screen.getByRole('button', { name: 'Make this chart with AI' })).toBeInTheDocument() // try again
    expect(screen.getByRole('img', { name: /bar chart/i })).toBeInTheDocument()                // the chart and the
    fireEvent.click(screen.getByRole('button', { name: 'Table' }))                               // table stay
    expect(await screen.findByText('Aurora Fluid Power Limited')).toBeInTheDocument()
  })

  it('offers the AI button even when the rows fit no built-in chart', async () => {
    const ONE_ROW = { ...ROWS, rows: ROWS.rows.slice(0, 1), row_count: 1 }
    fakeFetch({ '/api/questions/7/rows': { body: ONE_ROW } })

    render(<AnswerCard card={{ ...OK, text: 'Invoice value as a gauge chart' }} autoRows />)

    expect(await screen.findByRole('button', { name: 'Make this chart with AI' })).toBeInTheDocument()
    expect(screen.getByText('1,730,000.00')).toBeInTheDocument()
    await waitFor(() => expect(charts).toHaveLength(0))
  })
})

// 17-Nov: "show me colum grph of top 5 custmers by sales" drew sideways bars (long names): a column chart stands upright
const TOP_CUSTOMERS = {
  headers: [{ name: 'customer_name', num: false }, { name: 'net_sales_inr', num: true }],
  rows: [['Allied Castings Limited', '630,790,102.00'], ['Quantum Machine Tools Pvt Ltd', '449,674,398.25'],
    ['Supreme Machine Tools Pvt. Ltd.', '405,870,319.50'], ['Aravali Compressors Limited', '319,758,809.50'],
    ['Prime Auto Components LLP', '297,219,141.50']]
    .map(([name, value]) => [{ text: name, num: false }, { text: value, num: true }]),
  row_count: 5, truncated: false, rows_error: '',
}

describe('AnswerCard column chart (chart_kind "column")', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)

  it('draws the bars upright with the long names slanted', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: TOP_CUSTOMERS } })

    render(<AnswerCard card={{ ...OK, text: 'show me colum grph of top 5 custmers by sales', chart_kind: 'column' }}
      autoRows />)

    expect(await screen.findByRole('img', { name: /^Bar chart/ })).toBeInTheDocument()
    await waitFor(() => expect(lastChart()?.types()).toEqual(['bar']))
    const option = lastChart()?.option as {
      xAxis: { type: string; axisLabel: { rotate: number; formatter: (text: string) => string } } }
    expect(option.xAxis.type).toBe('category')       // the names along the bottom: the bars stand upright
    expect(option.xAxis.axisLabel.rotate).toBe(30)   // written slanted, so they still fit
    // in full up to 32 letters (17-Nov: cut at 20, "Allied Castings Lim...")
    expect(option.xAxis.axisLabel.formatter('Supreme Machine Tools Pvt. Ltd.')).toBe('Supreme Machine Tools Pvt. Ltd.')
  })

  it('keeps the bars sideways for the same names without a column wish', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: TOP_CUSTOMERS } })

    render(<AnswerCard card={{ ...OK, text: 'top 5 customers by sales as a bar chart', chart_kind: 'bar' }} autoRows />)

    await waitFor(() => expect(lastChart()?.types()).toEqual(['bar']))
    const option = lastChart()?.option as { yAxis: { type: string } }
    expect(option.yAxis.type).toBe('category')       // the names down the side
  })
})

// 17-Nov: the AI's SQL can be copied (everyone) and opened in the SQL page (admins)
describe('AnswerCard SQL buttons', () => {
  it('copies the whole SQL and says "Copied"', async () => {
    fakeFetch({})
    const writeText = vi.fn(() => Promise.resolve())
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    onTestFinished(() => { Reflect.deleteProperty(navigator, 'clipboard') })

    render(<AnswerCard card={OK} />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy SQL' }))

    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
    expect(writeText).toHaveBeenCalledWith(OK.sql)
    expect(screen.queryByRole('button', { name: /Open in SQL page/ })).not.toBeInTheDocument()   // not an admin
  })

  it('opens the SQL in the SQL page for an admin', () => {
    fakeFetch({})
    const open = vi.spyOn(window, 'open').mockImplementation(() => null)
    onTestFinished(() => { open.mockRestore(); window.localStorage.removeItem('mi.sqlOpen') })

    render(<AnswerCard card={OK} staff />)
    fireEvent.click(screen.getByRole('button', { name: /Open in SQL page/ }))

    expect(open).toHaveBeenCalledWith('/sql', '_blank', 'noopener')
    expect(JSON.parse(window.localStorage.getItem('mi.sqlOpen') ?? '{}').sql).toBe(OK.sql)
  })
})

// 19-Nov: "Which products have the most stock right now?" drew stock_value_inr by the long descriptions - now the AI
// names the columns (card.chart_columns) and the page draws exactly those when the rows have them
const STOCK_ROWS = {
  headers: [{ name: 'report_date', num: false }, { name: 'product_code', num: false }, { name: 'description', num: false },
    { name: 'item_group', num: false }, { name: 'stock_qty', num: true }, { name: 'stock_value_inr', num: true }],
  rows: [['CIH-2040', 'Cast iron housing for coolant pump 2040 series', '1,250', '4,812,500.00'],
    ['CIH-2060', 'Cast iron housing for coolant pump 2060 series', '980', '5,096,000.00'],
    ['TRP-110', 'Trochoid pump 110 with motor flange', '540', '8,100,000.00']]
    .map(([code, name, qty, value]) => [{ text: '31-Oct-2026', num: false }, { text: code, num: false },
      { text: name, num: false }, { text: 'Castings', num: false }, { text: qty, num: true }, { text: value, num: true }]),
  row_count: 3, truncated: false, rows_error: '',
}
const STOCK_CARD: Card = { ...OK, text: 'Which products have the most stock right now?', chart_kind: 'bar' }

describe('AnswerCard columns from the AI (chart_columns)', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)

  it('draws stock_qty with the product codes as the names', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: STOCK_ROWS } })

    render(<AnswerCard card={{ ...STOCK_CARD, chart_columns: { value: 'stock_qty', label: 'product_code' } }} autoRows />)

    expect(await screen.findByRole('img', { name: /stock_qty by product_code/ })).toBeInTheDocument()
    await waitFor(() => expect(lastChart()?.types()).toEqual(['bar']))
    const option = lastChart()?.option as { xAxis: { data: string[] }; series: { data: unknown[] }[] }
    expect(option.xAxis.data).toEqual(['CIH-2040', 'CIH-2060', 'TRP-110'])
  })

  it('falls back to its own choice for names the rows do not have', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: STOCK_ROWS } })

    render(<AnswerCard card={{ ...STOCK_CARD, chart_columns: { value: 'qty_on_hand', label: 'product_code' } }} autoRows />)

    expect(await screen.findByRole('img', { name: /stock_value_inr by description/ })).toBeInTheDocument()
  })

  it('keeps the old choice for an answer without names (saved before 19-Nov)', async () => {
    fakeFetch({ '/api/questions/7/rows': { body: STOCK_ROWS } })

    render(<AnswerCard card={STOCK_CARD} autoRows />)

    expect(await screen.findByRole('img', { name: /stock_value_inr by description/ })).toBeInTheDocument()
  })
})

// 09-Dec: a company-forecast answer (card.forecast): the tooltip of a month shows its top categories (10-Dec: the
// fixed "Break this forecast down" buttons and the month click are gone - follow-ups come from the AI, see below)
describe('AnswerCard - the top categories of a forecast month', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)
  afterEach(() => { forgetForecastCategories() })

  const FORECAST: Card = {
    ...OK, id: 21, text: 'what is my next 6 months sales', forecast: true, row_count: 3, followups: [],
    sql: "SELECT sales_month, forecast_inr FROM ml_sales_forecast WHERE level = 'TOTAL' ORDER BY period_start",
    rows_url: '/api/questions/21/rows', excel_url: '/api/questions/21/excel',
  }
  const MONTHS = {
    headers: [{ name: 'sales_month', num: false }, { name: 'forecast_inr', num: true }],
    rows: [[{ text: 'Nov 2026', num: false }, { text: '547,715,300.00', num: true }],
           [{ text: 'Dec 2026', num: false }, { text: '523,211,675.00', num: true }],
           [{ text: 'Mar 2027', num: false }, { text: '585,758,436.00', num: true }]],
    row_count: 3, truncated: false, rows_error: '',
  }
  const CATEGORIES = {
    error: null,
    months: [{ sales_month: 'Mar 2027', not_classified: 189702798.83, products_inr: 573291523.99,
               top: [{ category: 'GCI', forecast_inr: 66976274.72 }, { category: 'Procon <Pumps>', forecast_inr: 61143345.73 }] }],
  }

  it('the tooltip of a month names its top categories; no fixed buttons', async () => {
    const fetch = fakeFetch({ '/api/questions/21/rows': { body: MONTHS }, '/api/insights?forecast_categories=1': { body: CATEGORIES } })
    render(<AnswerCard card={FORECAST} autoRows onFollowUp={vi.fn()} />)
    await screen.findByRole('img', { name: /line chart/i })
    await waitFor(() => {
      const tip = lastChart().option?.tooltip?.formatter?.([{ dataIndex: 2, seriesIndex: 0 }]) as string
      expect(tip).toContain('Top categories (forecast)')
    })
    const tip = lastChart().option?.tooltip?.formatter?.([{ dataIndex: 2, seriesIndex: 0 }]) as string
    expect(tip).toContain('GCI')
    expect(tip).toContain('6.7 Cr')
    expect(tip).toContain('Procon &lt;Pumps&gt;')            // names are escaped
    expect(tip).toContain('Not classified')
    expect(lastChart().option?.tooltip?.formatter?.([{ dataIndex: 0, seriesIndex: 0 }])).not.toContain('Top categories')
    expect(fetch.mock.calls.filter(([u]) => u === '/api/insights?forecast_categories=1')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'By category' })).toBeNull()          // 10-Dec: no fixed questions
  })
})

// 10-Dec: an answer of actual net sales by sales month (card.sales_trend): the tooltip of a month shows its top
// categories with their share
describe('AnswerCard - the top categories of a month of actual sales', () => {
  beforeAll(async () => { await import('../charts/AnswerChart') }, 30_000)
  afterEach(() => { forgetSalesCategories() })

  const SALES: Card = {
    ...OK, id: 22, text: 'show net sales month by month from Aug 2026 to Oct 2026', sales_trend: true, row_count: 3,
    followups: [], sql: 'SELECT c.sales_month, ROUND(SUM(il.net_taxable_value), 2) AS net_sales_inr FROM fact_invoice_lines il '
      + 'JOIN dim_calendar c ON c.date_id = il.invoice_date_id GROUP BY c.sales_month, c.sales_period_start',
    rows_url: '/api/questions/22/rows', excel_url: '/api/questions/22/excel',
  }
  const MONTHS = {
    headers: [{ name: 'sales_month', num: false }, { name: 'net_sales_inr', num: true }],
    rows: [[{ text: 'Aug 2026', num: false }, { text: '466,556,045.75', num: true }],
           [{ text: 'Sep 2026', num: false }, { text: '472,683,542.23', num: true }],
           [{ text: 'Oct 2026', num: false }, { text: '517,494,492.75', num: true }]],
    row_count: 3, truncated: false, rows_error: '',
  }
  const CATEGORIES = {
    error: null,
    months: [{ sales_month: 'Oct 2026', not_classified: 172627916, total_inr: 517494492.75,
               top: [{ category: 'GCI', net_sales_inr: 64198334.5 }, { category: 'Procon Pumps', net_sales_inr: 56211572.5 }] }],
  }

  it('the tooltip of a month names its top categories with their share', async () => {
    const fetch = fakeFetch({ '/api/questions/22/rows': { body: MONTHS }, '/api/insights?sales_categories=1': { body: CATEGORIES } })
    render(<AnswerCard card={SALES} autoRows onFollowUp={vi.fn()} />)
    await screen.findByRole('img', { name: /chart/i })
    await waitFor(() => {
      const tip = lastChart().option?.tooltip?.formatter?.([{ dataIndex: 2, seriesIndex: 0 }]) as string
      expect(tip).toContain('Top categories (net sales)')
    })
    const tip = lastChart().option?.tooltip?.formatter?.([{ dataIndex: 2, seriesIndex: 0 }]) as string
    expect(tip).toContain('GCI')
    expect(tip).toContain('12% · ')                          // 6.4 Cr of 51.7 Cr
    expect(tip).toContain('Not classified')
    expect(lastChart().option?.tooltip?.formatter?.([{ dataIndex: 0, seriesIndex: 0 }])).not.toContain('Top categories')
    expect(fetch.mock.calls.filter(([u]) => u === '/api/insights?sales_categories=1')).toHaveLength(1)
    expect(fetch.mock.calls.filter(([u]) => u === '/api/insights?forecast_categories=1')).toHaveLength(0)
  })
})

// 10-Dec: "Ask next" - the AI's follow-up questions under an answer in a chat (none is written in the code)
describe('AnswerCard - the follow-ups the AI suggests', () => {
  const GENERAL: Card = { ...OK, id: 30, status: 'general', has_rows: false, sql: '', rows_url: '', excel_url: '', followups: [] }
  const NEXT = ['Which categories made the Oct 2026 sales?', 'How do Oct 2026 sales compare with Oct 2025?']

  it('the newest answer asks the AI once and shows its questions; a click asks one in the chat', async () => {
    const fetch = fakeFetch({ '/api/questions/30/followups': { body: { followups: NEXT } } })
    const onFollowUp = vi.fn()
    render(<AnswerCard card={GENERAL} onFollowUp={onFollowUp} suggest />)
    expect(await screen.findByRole('button', { name: NEXT[0] })).toBeInTheDocument()
    expect(screen.getByText(/suggested by the AI/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: NEXT[1] }))
    expect(onFollowUp).toHaveBeenCalledWith(NEXT[1])
    const calls = fetch.mock.calls.filter(([u]) => u === '/api/questions/30/followups')
    expect(calls).toHaveLength(1)
    expect((calls[0][1] as RequestInit).method).toBe('POST')
  })

  it('kept questions show with no AI call; an older answer never asks', async () => {
    const fetch = fakeFetch({})
    const first = render(<AnswerCard card={{ ...GENERAL, followups: NEXT }} onFollowUp={vi.fn()} suggest />)
    expect(screen.getByRole('button', { name: NEXT[0] })).toBeInTheDocument()
    first.unmount()
    render(<AnswerCard card={GENERAL} onFollowUp={vi.fn()} />)                  // not the newest: nothing asked
    expect(screen.queryByText(/Ask next/)).toBeNull()
    expect(fetch.mock.calls.filter(([u]) => String(u).includes('/followups'))).toHaveLength(0)
  })

  it('no AI answer: no suggestions, and outside a chat or for a failed answer nothing at all', async () => {
    const fetch = fakeFetch({ '/api/questions/30/followups': { status: 503, body: { detail: 'The AI is busy.' } } })
    const first = render(<AnswerCard card={GENERAL} onFollowUp={vi.fn()} suggest />)
    await waitFor(() => expect(fetch.mock.calls.filter(([u]) => String(u).includes('/followups'))).toHaveLength(1))
    await waitFor(() => expect(screen.queryByText(/Ask next/)).toBeNull())
    first.unmount()
    render(<AnswerCard card={{ ...GENERAL, followups: NEXT }} suggest />)       // a saved answer on its own page
    expect(screen.queryByText(/Ask next/)).toBeNull()
  })
})
