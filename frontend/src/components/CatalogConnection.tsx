// 21-Dec: the Data Catalog page's connection form (admins only): the catalog address and a read-only access token,
// Test connection (nothing saved), Save (the server checks it first and keeps the token encrypted) and Remove. The
// token is never shown again - only its last 4 characters; the field stays empty and a blank token keeps the saved one.
import { CheckCircle2, KeyRound, Loader2, XCircle } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { problemText } from '../api'
import { catalogApi } from '../catalogApi'
import type { CatalogConnectionState } from '../catalogTypes'
import { NOTE } from './maintenanceParts'

const FIELD = 'flex min-w-0 flex-col gap-1 text-[13px] font-medium text-heading'
type Busy = '' | 'test' | 'save' | 'remove'

export default function CatalogConnectionForm({ state, onSaved, onCancel }:
  { state: CatalogConnectionState; onSaved: () => void; onCancel?: () => void }) {
  const [url, setUrl] = useState(state.url ?? '')
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState<Busy>('')
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null)
  const saved = state.source === 'page'

  async function run(kind: Busy, work: () => Promise<{ ok: boolean; message: string }>) {
    setBusy(kind)
    setResult(null)
    try {
      const reply = await work()
      setResult({ ok: reply.ok, text: reply.message })
      return reply.ok
    } catch (err) {
      setResult({ ok: false, text: problemText(err, 'That did not work - please try again.') })
      return false
    } finally {
      setBusy('')
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    if (await run('save', () => catalogApi.saveConnection(url, token))) {
      setToken('')
      onSaved()
    }
  }

  async function remove() {
    if (await run('remove', async () => { await catalogApi.removeConnection(); return { ok: true, message: 'The saved connection was removed.' } })) onSaved()
  }

  const tokenHint = state.token_hint ? `In use: ${state.token_hint} - paste a new one to change it` : 'Paste the read-only bot token'
  return (
    <form onSubmit={save} aria-label="Catalog connection" className="flex flex-col gap-3" autoComplete="off">
      <h3 className="m-0 flex items-center gap-2 text-[14px] font-semibold text-heading">
        <KeyRound aria-hidden="true" className="size-4 text-primary" />Connect the data catalog
      </h3>
      <p className={cn(NOTE, 'm-0')}>
        The catalog&apos;s address and the token of a read-only bot (in the catalog: Settings → Bots → a new bot with a
        view role). The token is stored encrypted and never shown again.
      </p>
      <div className="grid gap-3 @[700px]:grid-cols-2">
        <label className={FIELD}>
          Catalog address
          <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="http://192.168.1.183:8591"
            inputMode="url" spellCheck={false} required />
        </label>
        <label className={FIELD}>
          Access token
          <Input type="password" value={token} onChange={(e) => setToken(e.target.value)} placeholder={tokenHint}
            autoComplete="new-password" spellCheck={false} />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="outline" disabled={Boolean(busy) || !url.trim()}
          onClick={() => run('test', () => catalogApi.testConnection(url, token))}>
          {busy === 'test' && <Loader2 aria-hidden="true" className="animate-spin" />}Test connection
        </Button>
        <Button type="submit" disabled={Boolean(busy) || !url.trim() || (!token.trim() && !state.token_hint)}>
          {busy === 'save' && <Loader2 aria-hidden="true" className="animate-spin" />}Save
        </Button>
        {saved && (
          <Button type="button" variant="ghost" disabled={Boolean(busy)} onClick={remove}>Remove saved connection</Button>
        )}
        {onCancel && <Button type="button" variant="ghost" disabled={Boolean(busy)} onClick={onCancel}>Close</Button>}
      </div>
      {result && (
        <p role="status" className={cn('m-0 flex items-start gap-2 text-[13px]', result.ok ? 'text-success' : 'text-destructive')}>
          {result.ok ? <CheckCircle2 aria-hidden="true" className="mt-0.5 size-4 flex-none" />
            : <XCircle aria-hidden="true" className="mt-0.5 size-4 flex-none" />}
          {result.text}
        </p>
      )}
      {state.updated_by && (
        <p className={cn(NOTE, 'm-0')}>Last saved by {state.updated_by}.</p>
      )}
    </form>
  )
}
