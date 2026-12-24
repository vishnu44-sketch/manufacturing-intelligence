// New tables (a card of the Documents page): nothing new / the list / the AI writing / the draft in the text box /
// approve, reject / the approved notes with Remove / a note that is saved but not loaded yet, with "Load now".
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { NewTablesCheck, TableNote, TableNotes } from '../newTablesApi'
import { callsTo, fakeFetch, type Replies } from '../test/fakeFetch'
import { renderAt } from '../test/render'
import NewTables from './NewTables'

const NOTE = '## fact_dispatch_plans - one planned dispatch\n\nOne row per plan.\n- `plan_id` BIGINT: to confirm'
const EMPTY: TableNotes = { approved: [], drafts: [], leaving: [] }
const FOUND: NewTablesCheck = {
  table_count: 70, gone: [],
  tables: [
    { table: 'Odd-Name', columns: 1, can_add: false, status: '', note: '', by: '', at: '',
      why_not: 'Its name has capital letters or special characters, so a note cannot be added for it here.' },
    { table: 'fact_dispatch_plans', columns: 4, can_add: true, why_not: '', status: '', note: '', by: '', at: '' },
    { table: 'fact_old', columns: 2, can_add: true, why_not: '', status: 'rejected', note: '', by: 'boss', at: '24 Dec 2026 10:15 AM' },
  ],
}
const DRAFT: TableNote = { table: 'fact_dispatch_plans', note: NOTE, status: 'draft', in_notes: false, ai: true, by: 'boss', at: '24 Dec 2026 10:20 AM' }
const APPROVED: TableNote = { ...DRAFT, status: 'approved', in_notes: true }

function page(replies: Replies) {
  const fetch = fakeFetch({ '/api/new-tables': { body: EMPTY }, ...replies })
  renderAt('/documents', <NewTables />)
  return fetch
}

describe('NewTables', () => {
  it('says so when there is nothing new', async () => {
    const fetch = page({ '/api/new-tables/check': { body: { tables: [], gone: [], table_count: 69 } } })

    expect(await screen.findByText('No approved notes yet.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/new-tables/check', 'GET')).toHaveLength(0)   // only on the button
    fireEvent.click(screen.getByRole('button', { name: 'Check for new tables' }))

    expect(await screen.findByText('No new tables. The Assistant has a note for all 69 tables.')).toBeInTheDocument()
  })

  it('lists the tables without a note', async () => {
    page({ '/api/new-tables/check': { body: FOUND } })
    fireEvent.click(await screen.findByRole('button', { name: 'Check for new tables' }))

    expect(await screen.findByText('3 tables have no note')).toBeInTheDocument()
    expect(screen.getByText('4 columns')).toBeInTheDocument()
    expect(screen.getByText(/Its name has capital letters/)).toBeInTheDocument()
    expect(screen.getByText('REJECTED')).toBeInTheDocument()
    expect(screen.getByText('by boss, 24 Dec 2026 10:15 AM')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Write a note' })).toHaveLength(2)   // not for the odd name
    expect(screen.getAllByRole('button', { name: 'Reject' })).toHaveLength(1)         // not for the rejected one
  })

  it('shows the AI draft in a text box, and Approve sends the corrected note', async () => {
    let approved = false
    const fetch = page({
      '/api/new-tables': () => ({ body: approved ? { ...EMPTY, approved: [APPROVED] } : EMPTY }),
      '/api/new-tables/check': () => ({ body: approved ? { ...FOUND, tables: [FOUND.tables[0]] } : FOUND }),
      '/api/new-tables/draft': { body: { note: DRAFT, ai: true, message: 'The AI wrote this draft from the table\'s columns and its first rows. Check every line before you approve.' } },
      '/api/new-tables/approve': () => { approved = true; return { body: { note: APPROVED, loaded: true, message: 'Approved. The Assistant can use this table now.' } } },
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Check for new tables' }))
    await screen.findByText('3 tables have no note')

    fireEvent.click(screen.getAllByRole('button', { name: 'Write a note' })[0])
    expect(screen.getByText('The AI is writing a note for fact_dispatch_plans…')).toBeInTheDocument()
    const box = await screen.findByLabelText('Note for fact_dispatch_plans') as HTMLTextAreaElement
    expect(box.value).toBe(NOTE)
    expect(screen.getByText(/Check every line before you approve/)).toBeInTheDocument()
    expect(callsTo(fetch, '/api/new-tables/draft')).toEqual([{ table: 'fact_dispatch_plans' }])   // ONE AI call
    expect(callsTo(fetch, '/api/new-tables/approve')).toHaveLength(0)                             // nothing added yet

    const corrected = NOTE.replace('to confirm', 'Key of the plan.')
    fireEvent.change(box, { target: { value: corrected } })
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))

    expect(await screen.findByText('Approved. The Assistant can use this table now.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/new-tables/approve')).toEqual([{ table: 'fact_dispatch_plans', note: corrected }])
    expect(screen.queryByLabelText('Note for fact_dispatch_plans')).not.toBeInTheDocument()
    expect(await screen.findByText('IN USE')).toBeInTheDocument()
    expect(screen.getByText('approved by boss, 24 Dec 2026 10:20 AM')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByText('1 table has no note')).toBeInTheDocument())      // checked again
  })

  it('shows the blank form when the AI could not write, and an error of the server as it is', async () => {
    page({
      '/api/new-tables/check': { body: FOUND },
      '/api/new-tables/draft': { body: { note: { ...DRAFT, ai: false }, ai: false, message: 'The AI could not write a draft right now. A blank note with the table\'s columns is ready below - fill it in by hand, or try again later.' } },
      '/api/new-tables/approve': { status: 400, body: { detail: 'Keep the first line as it is: "## fact_dispatch_plans - " followed by what one row is.' } },
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Check for new tables' }))
    await screen.findByText('3 tables have no note')
    fireEvent.click(screen.getAllByRole('button', { name: 'Write a note' })[0])

    expect(await screen.findByText(/fill it in by hand/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Keep the first line as it is')
    expect(screen.getByLabelText('Note for fact_dispatch_plans')).toBeInTheDocument()   // the text is still there
  })

  it('rejects a table', async () => {
    const fetch = page({
      '/api/new-tables/check': { body: FOUND },
      '/api/new-tables/reject': { body: { message: 'Rejected. The Assistant gets no note for this table.' } },
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Check for new tables' }))
    await screen.findByText('3 tables have no note')
    fireEvent.click(screen.getByRole('button', { name: 'Reject' }))

    expect(await screen.findByText('Rejected. The Assistant gets no note for this table.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/new-tables/reject')).toEqual([{ table: 'fact_dispatch_plans' }])
  })

  it('opens a kept draft without asking the AI', async () => {
    const fetch = page({ '/api/new-tables': { body: { ...EMPTY, drafts: [DRAFT] } } })

    expect(await screen.findByText('Drafts waiting for your decision')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Open draft' }))

    expect((screen.getByLabelText('Note for fact_dispatch_plans') as HTMLTextAreaElement).value).toBe(NOTE)
    expect(callsTo(fetch, '/api/new-tables/draft')).toHaveLength(0)
  })

  it('removes an approved note only after a yes', async () => {
    let removed = false
    const fetch = page({
      '/api/new-tables': () => ({ body: removed ? EMPTY : { ...EMPTY, approved: [APPROVED] } }),
      '/api/new-tables/remove': () => { removed = true; return { body: { note: { ...APPROVED, status: 'removed', in_notes: false }, unloaded: true, message: 'Removed. The Assistant no longer has a note for this table.' } } },
    })
    expect(await screen.findByText('IN USE')).toBeInTheDocument()
    expect(screen.getByText(/One row per plan\./)).toBeInTheDocument()   // the note can be read

    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    expect(screen.getByText('The Assistant will lose this note.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/new-tables/remove')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Yes, remove' }))

    expect(await screen.findByText('Removed. The Assistant no longer has a note for this table.')).toBeInTheDocument()
    expect(callsTo(fetch, '/api/new-tables/remove')).toEqual([{ table: 'fact_dispatch_plans' }])
    expect(await screen.findByText('No approved notes yet.')).toBeInTheDocument()
  })

  it('offers "Load now" for a saved note that is not loaded, and "Try again" for a removed one still loaded', async () => {
    const waiting = { ...APPROVED, in_notes: false }
    const leaving: TableNote = { ...APPROVED, table: 'fact_old', status: 'removed', in_notes: true }
    const fetch = page({
      '/api/new-tables': { body: { approved: [waiting], drafts: [], leaving: [leaving] } },
      '/api/new-tables/load': { body: { note: waiting, loaded: false, message: 'The note is approved and saved, but it is not in the Assistant\'s notes yet: The vector database (Qdrant) is not reachable - an admin must start it. Press "Load now" to try again.' } },
    })
    expect(await screen.findByText('NOT LOADED YET')).toBeInTheDocument()
    const still = screen.getByText(/is still in the Assistant's notes/).closest('div') as HTMLElement
    expect(within(still).getByRole('button', { name: 'Try again' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Load now' }))

    expect(await screen.findByText(/approved and saved, but it is not in the Assistant's notes yet/)).toBeInTheDocument()
    expect(callsTo(fetch, '/api/new-tables/load')).toEqual([{ table: 'fact_dispatch_plans' }])
  })

  it('shows a plain message when the database cannot be read', async () => {
    page({ '/api/new-tables/check': { status: 503, body: { detail: 'The company data (MySQL) cannot be read right now. Please try again in a moment.' } } })
    fireEvent.click(await screen.findByRole('button', { name: 'Check for new tables' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('cannot be read right now')
  })

  it('uses no data-source words', async () => {
    page({ '/api/new-tables': { body: { approved: [APPROVED], drafts: [], leaving: [] } }, '/api/new-tables/check': { body: FOUND } })
    fireEvent.click(await screen.findByRole('button', { name: 'Check for new tables' }))
    await screen.findByText('3 tables have no note')
    expect(document.body.textContent ?? '').not.toMatch(/demo|simulated|synthetic|sample|generated|real data/i)
  })
})
