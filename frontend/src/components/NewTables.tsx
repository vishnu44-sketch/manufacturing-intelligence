// 24-Dec: "New tables" - a card of the Documents page (staff). A table that is new in the company database has no
// note, so the Assistant does not know what it holds. Here an admin checks for such tables, lets the AI write a first
// note from the table's columns and first rows, corrects it in the text box and approves or rejects it. Only an
// approved note reaches the Assistant; it can be removed again. A table the admin does not want a note for is hidden
// from the list ("Hide", or "Hide all"); "Hidden tables" shows them with "Unhide". Hiding changes nothing for the
// Assistant. "Reject" is only in the note's text box: it throws the draft out. (portal/new_tables.py)
import { useEffect, useState } from 'react'
import { ApiError, AuthError } from '../api'
import { type NewTable, type NewTablesCheck, type TableNote, type TableNotes, newTablesApi } from '../newTablesApi'

const FAILED = 'That did not work. Please try again.'

function problem(err: unknown): string {
  return err instanceof ApiError ? err.message : FAILED
}

function statusChip(status: string): string {
  return status === 'draft' ? 'info' : 'skip'
}

export default function NewTables() {
  const [notes, setNotes] = useState<TableNotes | null>(null)
  const [found, setFound] = useState<NewTablesCheck | null>(null)
  const [busy, setBusy] = useState('')          // what is running: 'check', 'draft:<table>', 'approve', ...
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [open, setOpen] = useState<{ table: string; text: string; hint: string } | null>(null)
  const [asking, setAsking] = useState('')      // the approved table whose "Remove" waits for a yes
  const [askingAll, setAskingAll] = useState(false)   // "Hide all" waits for a yes
  const [showHidden, setShowHidden] = useState(false)

  const loadNotes = () => newTablesApi.notes().then(setNotes)

  useEffect(() => {
    let gone = false
    newTablesApi.notes()
      .then((body) => { if (!gone) setNotes(body) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problem(err)) })
    return () => { gone = true }
  }, [])

  /** Run one action: one at a time, its error shown in the card; the lists are read again after it. */
  async function run(name: string, action: () => Promise<string | void>, recheck = true) {
    if (busy) return
    setBusy(name)
    setError('')
    setMessage('')
    try {
      const text = await action()
      if (text) setMessage(text)
      await loadNotes()
      if (recheck && found) setFound(await newTablesApi.check())
    } catch (err) {
      if (!(err instanceof AuthError)) setError(problem(err))
    } finally {
      setBusy('')
    }
  }

  const check = () => run('check', async () => { setFound(await newTablesApi.check()) }, false)

  const write = (table: string) => run(`draft:${table}`, async () => {
    const reply = await newTablesApi.draft(table)
    setOpen({ table, text: reply.note.note, hint: reply.message })
  })

  const approve = () => open && run('approve', async () => {
    const reply = await newTablesApi.approve(open.table, open.text)
    setOpen(null)
    return reply.message
  })

  const reject = (table: string) => run(`reject:${table}`, async () => {
    const reply = await newTablesApi.reject(table)
    if (open?.table === table) setOpen(null)
    return reply.message
  })

  const hide = (table: string) => run(`hide:${table}`, async () => {
    const reply = await newTablesApi.hide(table)
    if (open?.table === table) setOpen(null)
    return reply.message
  })

  const hideAll = () => found && run('hide-all', async () => {
    setAskingAll(false)
    const reply = await newTablesApi.hideAll(found.tables.map((item) => item.table))
    if (open && reply.hidden.includes(open.table)) setOpen(null)
    return reply.message
  })

  const unhide = (table: string) => run(`unhide:${table}`, async () => (await newTablesApi.unhide(table)).message)

  const remove = (table: string) => run(`remove:${table}`, async () => {
    setAsking('')
    return (await newTablesApi.remove(table)).message
  })

  const loadNow = (table: string) => run(`load:${table}`, async () => (await newTablesApi.load(table)).message)

  const openDraft = (item: NewTable | TableNote) => {
    setMessage('')
    setOpen({ table: item.table, text: item.note, hint: '' })
  }

  const drafting = busy.startsWith('draft:') ? busy.slice(6) : ''
  const hidden = found?.hidden ?? []

  return (
    <div className="card">
      <div className="h2">New tables</div>
      <div className="mut">
        When a table is added to the company database, the Assistant cannot use it well until it has a note that says
        what the table holds. Check for new tables, let the AI write a first note, correct it, then approve it.
        Nothing reaches the Assistant until you approve.
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2.5">
        <button type="button" className="btn primary" disabled={!!busy} onClick={check}>
          {busy === 'check' ? 'Checking…' : 'Check for new tables'}
        </button>
        {drafting && <span className="mut" role="status">The AI is writing a note for {drafting}…</span>}
      </div>

      {error && <div className="errbox mt-3" role="alert">{error}</div>}
      {message && <div className="okbox mt-3" role="status">{message}</div>}

      {open && (
        <div className="mt-4">
          <div className="h2">Note for {open.table}</div>
          {open.hint && <div className="mut mb-2">{open.hint}</div>}
          <textarea className="w-full font-mono text-[12.5px]" rows={14} maxLength={8000} value={open.text}
                    aria-label={`Note for ${open.table}`} disabled={!!busy}
                    onChange={(e) => setOpen({ ...open, text: e.target.value })} />
          <div className="mut mt-1">
            Keep the first line as it is. One line for each column. Where the note says "to confirm", write the meaning
            if you know it - the Assistant reads this note as it is.
          </div>
          <div className="mt-2.5 flex flex-wrap gap-2.5">
            <button type="button" className="btn primary" disabled={!!busy || !open.text.trim()} onClick={approve}>
              {busy === 'approve' ? 'Approving…' : 'Approve'}
            </button>
            <button type="button" className="btn secondary" disabled={!!busy} onClick={() => reject(open.table)}>Reject</button>
            <button type="button" className="btn secondary" disabled={!!busy} onClick={() => write(open.table)}>
              {drafting === open.table ? 'Writing…' : 'Ask the AI again'}
            </button>
            <button type="button" className="btn secondary" disabled={!!busy} onClick={() => setOpen(null)}>Close</button>
          </div>
        </div>
      )}

      {found && (
        <div className="mt-4">
          {found.tables.length === 0 ? (
            <div className="mut" role="status">
              {hidden.length > 0
                ? 'No new tables to look at.'
                : `No new tables. The Assistant has a note for all ${found.table_count} tables.`}
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2.5">
                <div className="h2 mb-0!">
                  {found.tables.length === 1 ? '1 table has no note' : `${found.tables.length} tables have no note`}
                </div>
                <span className="ml-auto flex flex-wrap items-center gap-2">
                  {askingAll ? (
                    <>
                      <span className="mut">
                        Hide {found.tables.length === 1 ? 'this table' : `all ${found.tables.length} tables`} from
                        this list? You can show them again under "Hidden tables".
                      </span>
                      <button type="button" className="btn secondary small" disabled={!!busy} onClick={hideAll}>
                        Yes, hide all
                      </button>
                      <button type="button" className="btn secondary small" onClick={() => setAskingAll(false)}>Keep</button>
                    </>
                  ) : (
                    <button type="button" className="btn secondary small" disabled={!!busy} onClick={() => setAskingAll(true)}>
                      Hide all
                    </button>
                  )}
                </span>
              </div>
              <div className="mut mt-1 mb-2.5">
                Hide a table you do not want a note for. It only leaves this list - nothing changes for the Assistant.
              </div>
              <div className="doc-list">
                {found.tables.map((item) => (
                  <div className="doc-piece flex flex-wrap items-center gap-2.5" key={item.table}>
                    <code>{item.table}</code>
                    <span className="mut">{item.columns} columns</span>
                    {item.status && <span className={`chip ${statusChip(item.status)}`}>{item.status.toUpperCase()}</span>}
                    {item.status && item.by && <span className="mut">by {item.by}, {item.at}</span>}
                    {!item.can_add && <span className="mut">{item.why_not}</span>}
                    <span className="ml-auto flex flex-wrap gap-2">
                      {item.can_add && item.status === 'draft' && (
                        <button type="button" className="btn secondary small" disabled={!!busy} onClick={() => openDraft(item)}>
                          Open draft
                        </button>
                      )}
                      {item.can_add && (
                        <button type="button" className="btn secondary small" disabled={!!busy} onClick={() => write(item.table)}>
                          {drafting === item.table ? 'Writing…' : 'Write a note'}
                        </button>
                      )}
                      <button type="button" className="btn secondary small" disabled={!!busy}
                              aria-label={`Hide ${item.table}`} onClick={() => hide(item.table)}>
                        Hide
                      </button>
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
          {hidden.length > 0 && (
            <div className="mt-2.5">
              <button type="button" className="link-btn" aria-expanded={showHidden}
                      onClick={() => setShowHidden(!showHidden)}>
                Hidden tables ({hidden.length})
              </button>
              {showHidden && (
                <div className="doc-list mt-1.5">
                  {hidden.map((item) => (
                    <div className="doc-piece flex flex-wrap items-center gap-2.5" key={item.table}>
                      <code>{item.table}</code>
                      <span className="mut">{item.columns} columns</span>
                      {item.at && <span className="mut">hidden by {item.by || '-'}, {item.at}</span>}
                      <button type="button" className="btn secondary small ml-auto" disabled={!!busy}
                              aria-label={`Unhide ${item.table}`} onClick={() => unhide(item.table)}>
                        Unhide
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
          {found.gone.length > 0 && (
            <div className="errbox mt-3">
              No longer in the database: {found.gone.join(', ')}. Remove the note below.
            </div>
          )}
        </div>
      )}

      {notes && !found && notes.drafts.length > 0 && (
        <div className="mt-4">
          <div className="h2">Drafts waiting for your decision</div>
          <div className="doc-list">
            {notes.drafts.map((item) => (
              <div className="doc-piece flex flex-wrap items-center gap-2.5" key={item.table}>
                <code>{item.table}</code>
                <span className="mut">drafted by {item.by || '-'}, {item.at}</span>
                <button type="button" className="btn secondary small ml-auto" disabled={!!busy} onClick={() => openDraft(item)}>
                  Open draft
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {notes && notes.leaving.length > 0 && (
        <div className="mt-4">
          {notes.leaving.map((item) => (
            <div className="errbox mt-2 flex flex-wrap items-center gap-2.5" key={item.table}>
              <span>The removed note for <code>{item.table}</code> is still in the Assistant's notes.</span>
              <button type="button" className="btn secondary small ml-auto" disabled={!!busy} onClick={() => loadNow(item.table)}>
                Try again
              </button>
            </div>
          ))}
        </div>
      )}

      {notes && (
        <div className="mt-4">
          <div className="h2">Approved notes</div>
          {notes.approved.length === 0 ? (
            <div className="mut">No approved notes yet.</div>
          ) : (
            <div className="doc-list">
              {notes.approved.map((item) => (
                <details className="doc-piece" key={item.table}>
                  <summary>
                    <code>{item.table}</code>
                    {item.in_notes
                      ? <span className="chip ok">IN USE</span>
                      : <span className="chip fail">NOT LOADED YET</span>}
                    <span className="mut">approved by {item.by || '-'}, {item.at}</span>
                    <span className="ml-auto flex flex-wrap gap-2">
                      {!item.in_notes && (
                        <button type="button" className="btn secondary small" disabled={!!busy}
                                onClick={(e) => { e.preventDefault(); loadNow(item.table) }}>
                          Load now
                        </button>
                      )}
                      {asking === item.table ? (
                        <>
                          <span className="mut">The Assistant will lose this note.</span>
                          <button type="button" className="btn secondary small" disabled={!!busy}
                                  onClick={(e) => { e.preventDefault(); remove(item.table) }}>
                            Yes, remove
                          </button>
                          <button type="button" className="btn secondary small"
                                  onClick={(e) => { e.preventDefault(); setAsking('') }}>
                            Keep
                          </button>
                        </>
                      ) : (
                        <button type="button" className="btn secondary small" disabled={!!busy}
                                onClick={(e) => { e.preventDefault(); setAsking(item.table) }}>
                          Remove
                        </button>
                      )}
                    </span>
                  </summary>
                  <pre className="doc-text">{item.note}</pre>
                </details>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
