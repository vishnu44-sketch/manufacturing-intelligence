// 15-Dec: the Document registry page (/registry, every user; in the menu under Intelligence). The production documents
// - drawings, STEP models, specifications, work instructions, test reports, certificates ... - with every version kept
// (never overwritten) and the links to what they belong to (items, BOM revisions, route operations, orders, lots,
// pumps, suppliers, instruments ...). API: registryApi.ts (portal/registry_api.py).
//   the list: search (number or title) and the filters type, status and linked kind go into the address
//     (?q= &type= &status= &kind=); at most 200 documents (the newest) - the server says when there are more;
//   one document (?doc=<id>): its versions (status, effective date, SHA-256, download) and its links;
//   staff only: a new document (number, type, title, owner role, file), a new version (file, note, effective date),
//     approve a draft version, add a link (kind + key [+ op no] [+ a pinned version]) and remove one.
// Everyone else reads and downloads only. Not the Administration "Documents" page (the PDFs the assistant reads).
import { ArrowLeft, Download, FileStack, FlaskConical, Link2, Plus, Search, Unlink, Upload } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import { AuthError, problemText } from '../api'
import { registryApi } from '../registryApi'
import type {
  RegistryChoice, RegistryDetail, RegistryDocType, RegistryLink, RegistryListReply, RegistryStatus, RegistryTargetKind,
  RegistryVersion,
} from '../registryTypes'
import { Link, useRouter } from '../router'
import { CAPTION, ErrorBox, LABEL, NOTE, SELECT } from './costShared'
import { stampText } from './materialsData'
import { Nothing, RowsTable, useReply } from './productionParts'
import { REGISTRY_STATUSES, type RegistryTo, registryPath, shortSha, sizeText, statusVariant } from './registryData'

const LINK = 'rounded-md font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-ring'
const FORM = 'flex min-w-0 flex-col gap-3 rounded-xl border border-border bg-card px-4 py-3.5'

export interface RegistryPageProps {
  canEdit: boolean // staff (me.is_staff): may add, approve and link; the server checks again
  doc?: number
  q?: string
  type?: string
  status?: string
  link?: string
}

/** The note on the demo files (the seed command's placeholders for the simulated production records). */
function DemoNote() {
  return (
    <div role="note" aria-label="Demo documents"
      className="flex items-start gap-3 rounded-xl border border-warning/35 bg-warning-soft px-4 py-3 text-[13px] leading-relaxed text-foreground">
      <FlaskConical aria-hidden="true" className="mt-0.5 size-5 flex-none text-warning" />
      <span>
        <span className="font-semibold text-heading">Demo documents. </span>
        The documents marked "Demo placeholder" are generated files for the simulated production records - not real
        drawings, reports or certificates.
      </span>
    </div>
  )
}

function useFailure() {
  const [problem, setProblem] = useState('')
  const fail = (fallback: string) => (err: unknown) => {
    if (!(err instanceof AuthError)) setProblem(problemText(err, fallback))
  }
  return { problem, setProblem, fail }
}

function Problem({ text }: { text: string }) {
  return text ? <p className="m-0 text-[12.5px] text-destructive" role="alert">{text}</p> : null
}

function KindSelect({ kinds, value, onChange, label, optional }:
  { kinds: RegistryChoice<RegistryTargetKind>[]; value: string; onChange: (v: string) => void; label: string; optional?: string }) {
  return (
    <label className={cn(LABEL, 'w-[200px]')}>
      {label}
      <select className={SELECT} value={value} onChange={(e) => onChange(e.target.value)}>
        {optional !== undefined && <option value="">{optional}</option>}
        {kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
      </select>
    </label>
  )
}

const opNumber = (text: string) => (text.trim() ? Number(text.trim()) : null)

// ------------------------------------------------------------------------------------------------ the list

function Filters({ to, reply }: { to: RegistryTo; reply: RegistryListReply | null }) {
  const { navigate } = useRouter()
  const [text, setText] = useState(to.q ?? '')
  const go = (change: Partial<RegistryTo>) => navigate(registryPath({ ...to, doc: 0, ...change }), { replace: true })
  const any = !!(to.q || to.type || to.status || to.link)
  return (
    <form className="flex flex-wrap items-end gap-3" role="search" aria-label="Find documents"
      onSubmit={(e) => { e.preventDefault(); go({ q: text }) }}>
      <label className={cn(LABEL, 'w-[240px] max-[520px]:w-full')}>
        Search
        <Input className="h-9" value={text} onChange={(e) => setText(e.target.value)} placeholder="Number or title" maxLength={100} />
      </label>
      <Button type="submit" size="sm"><Search aria-hidden="true" />Search</Button>
      <label className={cn(LABEL, 'w-[200px]')}>
        Type
        <select className={SELECT} value={to.type ?? ''} onChange={(e) => go({ type: e.target.value })}>
          <option value="">All types</option>
          {(reply?.doc_types ?? []).map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
        </select>
      </label>
      <label className={cn(LABEL, 'w-[150px]')}>
        Status
        <select className={SELECT} value={to.status ?? ''} onChange={(e) => go({ status: e.target.value })}>
          <option value="">All statuses</option>
          {REGISTRY_STATUSES.map((s) => <option key={s.value} value={s.value}>{s.name}</option>)}
        </select>
      </label>
      <KindSelect kinds={reply?.target_kinds ?? []} value={to.link ?? ''} onChange={(v) => go({ link: v })} label="Linked to" optional="Anything" />
      {any && (
        <Button type="button" variant="ghost" size="sm" onClick={() => { setText(''); navigate(registryPath({}), { replace: true }) }}>
          Clear filters
        </Button>
      )}
    </form>
  )
}

// ------------------------------------------------------------------------------------------------ staff: a new document

function NewDocumentForm({ reply, onMade, onCancel }:
  { reply: RegistryListReply; onMade: (detail: RegistryDetail) => void; onCancel: () => void }) {
  const [docNo, setDocNo] = useState('')
  const [docType, setDocType] = useState<RegistryDocType>(reply.doc_types[0]?.value ?? 'drawing')
  const [title, setTitle] = useState('')
  const [owner, setOwner] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [note, setNote] = useState('')
  const [effective, setEffective] = useState('')
  const [kind, setKind] = useState('')
  const [key, setKey] = useState('')
  const [op, setOp] = useState('')
  const [busy, setBusy] = useState(false)
  const { problem, setProblem, fail } = useFailure()

  function submit(event: FormEvent) {
    event.preventDefault()
    setProblem('')
    if (!title.trim()) return setProblem('Give the document a title.')
    if (!file) return setProblem('Choose the file of version 1.')
    if (kind && !key.trim()) return setProblem('Give the key of the link (e.g. FG00849), or choose no link.')
    setBusy(true)
    registryApi.newDocument({
      file, doc_type: docType, title: title.trim(), doc_no: docNo.trim() || undefined, note: note.trim() || undefined,
      owner_role: owner.trim() || undefined, effective_from: effective || undefined,
      target: kind ? { kind: kind as RegistryTargetKind, key: key.trim(), op_no: kind === 'route_operation' ? opNumber(op) : null } : undefined,
    })
      .then(onMade)
      .catch(fail("The document can't be added right now."))
      .finally(() => setBusy(false))
  }

  return (
    <form className={FORM} aria-label="New document" onSubmit={submit}>
      <h2 className="m-0 text-[15px] font-semibold text-heading">New document</h2>
      <div className="flex flex-wrap items-end gap-3">
        <label className={cn(LABEL, 'w-[200px]')}>
          Document number
          <Input className="h-9" value={docNo} onChange={(e) => setDocNo(e.target.value)} placeholder="Empty: DOC-000001 ..." maxLength={60} />
        </label>
        <label className={cn(LABEL, 'w-[200px]')}>
          Type
          <select className={SELECT} value={docType} onChange={(e) => setDocType(e.target.value as RegistryDocType)}>
            {reply.doc_types.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
        </label>
        <label className={cn(LABEL, 'min-w-[240px] flex-1')}>
          Title
          <Input className="h-9" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} />
        </label>
        <label className={cn(LABEL, 'w-[200px]')}>
          Owner role
          <Input className="h-9" value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="e.g. Quality engineer" maxLength={80} />
        </label>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <label className={cn(LABEL, 'w-[260px]')}>
          File
          <Input type="file" className="h-9" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <label className={cn(LABEL, 'min-w-[200px] flex-1')}>
          Note
          <Input className="h-9" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
        </label>
        <label className={cn(LABEL, 'w-[160px]')}>
          Effective from
          <Input type="date" className="h-9" value={effective} onChange={(e) => setEffective(e.target.value)} />
        </label>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <KindSelect kinds={reply.target_kinds} value={kind} onChange={setKind} label="Link to" optional="No link yet" />
        {kind && (
          <label className={cn(LABEL, 'w-[220px]')}>
            Key
            <Input className="h-9" value={key} onChange={(e) => setKey(e.target.value)} placeholder="e.g. FG00849" maxLength={60} />
          </label>
        )}
        {kind === 'route_operation' && (
          <label className={cn(LABEL, 'w-[110px]')}>
            Op no
            <Input className="h-9" inputMode="numeric" value={op} onChange={(e) => setOp(e.target.value)} />
          </label>
        )}
      </div>
      <p className={NOTE}>Allowed files: PDF, STEP, PNG, JPG, Word, Excel or text, up to 25 MB. Version 1 is a draft until it is approved; with no effective date it takes effect on the day it is approved.</p>
      <Problem text={problem} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={busy}><Upload aria-hidden="true" />{busy ? 'Adding…' : 'Add document'}</Button>
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  )
}

// ------------------------------------------------------------------------------------------------ one document

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className={CAPTION}>{label}</dt>
      <dd className="m-0 text-[12.5px] font-medium break-words text-heading">{children}</dd>
    </div>
  )
}

function DownloadButton({ version, docNo }: { version: RegistryVersion; docNo: string }) {
  const { problem, setProblem, fail } = useFailure()
  return (
    <>
      <Button type="button" variant="ghost" size="xs" aria-label={`Download ${docNo} v${version.version_no}`}
        onClick={() => { setProblem(''); registryApi.download(version).catch(fail("The file can't be downloaded right now.")) }}>
        <Download aria-hidden="true" />Download
      </Button>
      <Problem text={problem} />
    </>
  )
}

function UploadVersionForm({ documentId, onDone }: { documentId: number; onDone: (d: RegistryDetail) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [note, setNote] = useState('')
  const [effective, setEffective] = useState('')
  const [busy, setBusy] = useState(false)
  const [round, setRound] = useState(0) // a new file input after each upload
  const { problem, setProblem, fail } = useFailure()
  function submit(event: FormEvent) {
    event.preventDefault()
    setProblem('')
    if (!file) return setProblem('Choose the file of the new version.')
    setBusy(true)
    registryApi.newVersion(documentId, file, note.trim() || undefined, effective || undefined)
      .then((d) => { setFile(null); setNote(''); setEffective(''); setRound((n) => n + 1); onDone(d) })
      .catch(fail("The version can't be added right now."))
      .finally(() => setBusy(false))
  }
  return (
    <form className={FORM} aria-label="Upload a new version" onSubmit={submit}>
      <h3 className="m-0 text-[14px] font-semibold text-heading">Upload a new version</h3>
      <div className="flex flex-wrap items-end gap-3">
        <label className={cn(LABEL, 'w-[260px]')}>
          File
          <Input key={round} type="file" className="h-9" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </label>
        <label className={cn(LABEL, 'min-w-[200px] flex-1')}>
          Note
          <Input className="h-9" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="What changed" />
        </label>
        <label className={cn(LABEL, 'w-[160px]')}>
          Effective from
          <Input type="date" className="h-9" value={effective} onChange={(e) => setEffective(e.target.value)} />
        </label>
        <Button type="submit" size="sm" disabled={busy}><Upload aria-hidden="true" />{busy ? 'Uploading…' : 'Upload'}</Button>
      </div>
      <p className={NOTE}>The new version is a draft until it is approved. Older versions are kept.</p>
      <Problem text={problem} />
    </form>
  )
}

function AddLinkForm({ detail, kinds, onDone }:
  { detail: RegistryDetail; kinds: RegistryChoice<RegistryTargetKind>[]; onDone: (d: RegistryDetail) => void }) {
  const [kind, setKind] = useState<string>(kinds[0]?.value ?? 'item')
  const [key, setKey] = useState('')
  const [op, setOp] = useState('')
  const [version, setVersion] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const { problem, setProblem, fail } = useFailure()
  function submit(event: FormEvent) {
    event.preventDefault()
    setProblem('')
    if (!key.trim()) return setProblem('Give the key, e.g. FG00849 or LOT-RM0008-003.')
    setBusy(true)
    registryApi.addLink(detail.document.id, {
      target_kind: kind as RegistryTargetKind, target_key: key.trim(),
      op_no: kind === 'route_operation' ? opNumber(op) : null, version_no: version ? Number(version) : null,
      note: note.trim() || undefined,
    })
      .then((d) => { setKey(''); setOp(''); setVersion(''); setNote(''); onDone(d) })
      .catch(fail("The link can't be added right now."))
      .finally(() => setBusy(false))
  }
  return (
    <form className={FORM} aria-label="Add a link" onSubmit={submit}>
      <h3 className="m-0 text-[14px] font-semibold text-heading">Add a link</h3>
      <div className="flex flex-wrap items-end gap-3">
        <KindSelect kinds={kinds} value={kind} onChange={setKind} label="Kind" />
        <label className={cn(LABEL, 'w-[220px]')}>
          Key
          <Input className="h-9" value={key} onChange={(e) => setKey(e.target.value)} placeholder="e.g. FG00849" maxLength={60} />
        </label>
        {kind === 'route_operation' && (
          <label className={cn(LABEL, 'w-[110px]')}>
            Op no
            <Input className="h-9" inputMode="numeric" value={op} onChange={(e) => setOp(e.target.value)} />
          </label>
        )}
        <label className={cn(LABEL, 'w-[190px]')}>
          Version
          <select className={SELECT} value={version} onChange={(e) => setVersion(e.target.value)}>
            <option value="">Latest approved</option>
            {detail.versions.map((v) => <option key={v.id} value={v.version_no}>Pinned to v{v.version_no}</option>)}
          </select>
        </label>
        <label className={cn(LABEL, 'min-w-[160px] flex-1')}>
          Note
          <Input className="h-9" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
        </label>
        <Button type="submit" size="sm" disabled={busy}><Link2 aria-hidden="true" />{busy ? 'Adding…' : 'Add link'}</Button>
      </div>
      <p className={NOTE}>A route operation is the route (e.g. RT-FG00849-A) with its op no; no op no links the whole route.</p>
      <Problem text={problem} />
    </form>
  )
}

function linkVersionText(l: RegistryLink) {
  if (l.pinned) return `pinned to v${l.pinned_version_no ?? '?'}`
  return l.version ? `latest approved (v${l.version.version_no})` : 'no approved version yet'
}

function RemoveLink({ link, onDone }: { link: RegistryLink; onDone: (d: RegistryDetail) => void }) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const { problem, setProblem, fail } = useFailure()
  const name = `${link.target_kind_label} ${link.target_key}${link.op_no != null ? ` op ${link.op_no}` : ''}`
  if (!asking) {
    return (
      <Button type="button" variant="ghost" size="xs" aria-label={`Remove the link to ${name}`} onClick={() => setAsking(true)}>
        <Unlink aria-hidden="true" />Remove
      </Button>
    )
  }
  return (
    <span className="inline-flex flex-wrap items-center gap-1">
      <Button type="button" variant="destructive" size="xs" disabled={busy}
        onClick={() => {
          setBusy(true); setProblem('')
          registryApi.removeLink(link.id).then(onDone).catch(fail("The link can't be removed right now.")).finally(() => setBusy(false))
        }}>
        Yes, remove
      </Button>
      <Button type="button" variant="ghost" size="xs" onClick={() => setAsking(false)}>Keep</Button>
      <Problem text={problem} />
    </span>
  )
}

function ApproveButton({ version, docNo, onDone }: { version: RegistryVersion; docNo: string; onDone: (d: RegistryDetail) => void }) {
  const [busy, setBusy] = useState(false)
  const { problem, setProblem, fail } = useFailure()
  return (
    <>
      <Button type="button" variant="outline" size="xs" disabled={busy} aria-label={`Approve ${docNo} v${version.version_no}`}
        onClick={() => {
          setBusy(true); setProblem('')
          registryApi.approve(version.id).then(onDone).catch(fail("The version can't be approved right now.")).finally(() => setBusy(false))
        }}>
        Approve
      </Button>
      <Problem text={problem} />
    </>
  )
}

function DocumentDetailView({ docId, canEdit, kinds, back, onChanged }:
  { docId: number; canEdit: boolean; kinds: RegistryChoice<RegistryTargetKind>[]; back: string; onChanged: () => void }) {
  const [detail, setDetail] = useState<RegistryDetail | null>(null)
  const [error, setError] = useState('')
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let gone = false
    setError('')
    registryApi.detail(docId)
      .then((d) => { if (!gone) setDetail(d) })
      .catch((err) => { if (!gone && !(err instanceof AuthError)) setError(problemText(err, "This document can't be read right now.")) })
    return () => { gone = true }
  }, [docId, tries])

  const changed = (d: RegistryDetail) => { setDetail(d); onChanged() }
  if (error) {
    return (
      <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={() => setTries((n) => n + 1)}>Try again</Button>}>{error}</ErrorBox>
    )
  }
  if (!detail || detail.document.id !== docId) {
    return (
      <>
        <span className="sr-only" role="status">Loading the document…</span>
        <Skeleton className="h-48 w-full rounded-xl" aria-hidden="true" />
      </>
    )
  }
  const d = detail.document
  const edit = canEdit && detail.can_edit
  const versions = [...detail.versions].reverse() // newest first
  return (
    <Card className="flex min-w-0 flex-col gap-4 px-5 py-4 max-[760px]:px-3.5">
      <section aria-label={`Document ${d.doc_no}`} className="flex min-w-0 flex-col gap-4" data-registry-document={d.doc_no}>
        <p className="m-0 text-[13px]">
          <Link to={back} className={cn(LINK, 'inline-flex items-center gap-1')}><ArrowLeft aria-hidden="true" className="size-4" />All documents</Link>
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <FileStack aria-hidden="true" className="size-5 text-primary" />
          <h2 className="m-0 text-[16px] font-semibold text-heading">{d.doc_no}</h2>
          <span className="text-[13px] text-foreground">{d.title}</span>
          <Badge variant={statusVariant(d.status)}>{d.status}</Badge>
          {d.synthetic && <Badge variant="warning">Demo placeholder</Badge>}
        </div>
        <dl className="m-0 grid grid-cols-2 gap-x-4 gap-y-2 @min-[760px]:grid-cols-4">
          <Fact label="Type">{d.doc_type_label}</Fact>
          <Fact label="Owner role">{d.owner_role || '-'}</Fact>
          <Fact label="Added">{d.created_by || 'seed'} · {stampText(d.created_at)}</Fact>
          <Fact label="In effect">{d.approved_version ? `v${d.approved_version.version_no} from ${stampText(d.approved_version.effective_from)}` : 'no approved version'}</Fact>
        </dl>

        <div className="flex flex-col gap-1.5">
          <h3 className={CAPTION}>Versions</h3>
          <RowsTable label="Versions" rows={versions} rowKey={(v) => String(v.id)} limit={10}
            rowProps={(v) => ({ 'data-version': String(v.version_no) })}
            columns={[
              { head: 'Version', cell: (v) => `v${v.version_no}` },
              { head: 'Status', cell: (v) => <Badge variant={statusVariant(v.status)}>{v.status}</Badge> },
              { head: 'Effective from', cell: (v) => stampText(v.effective_from) },
              { head: 'File', cell: (v) => <span className="block min-w-[140px]">{v.file_name}<span className="block text-[11.5px] text-muted-foreground">{sizeText(v.size_bytes)}</span></span> },
              { head: 'SHA-256', cell: (v) => <code className="text-[11.5px]" title={v.sha256}>{shortSha(v.sha256)}</code> },
              { head: 'Uploaded', cell: (v) => `${v.uploaded_by || 'seed'} · ${stampText(v.uploaded_at)}` },
              { head: 'Approved', cell: (v) => (v.approved_at ? `${v.approved_by || 'seed'} · ${stampText(v.approved_at)}` : '-') },
              { head: 'Note', cell: (v) => v.note || '-' },
              { head: 'File actions', cell: (v) => (
                <span className="flex flex-wrap items-center gap-1">
                  <DownloadButton version={v} docNo={d.doc_no} />
                  {edit && v.status === 'draft' && <ApproveButton version={v} docNo={d.doc_no} onDone={changed} />}
                </span>
              ) },
            ]} />
        </div>

        <div className="flex flex-col gap-1.5">
          <h3 className={CAPTION}>Linked to</h3>
          {detail.links.length ? (
            <RowsTable label="Links" rows={detail.links} rowKey={(l) => String(l.id)} limit={15}
              rowProps={(l) => ({ 'data-link': `${l.target_kind}|${l.target_key}` })}
              columns={[
                { head: 'Kind', cell: (l) => l.target_kind_label },
                { head: 'Key', cell: (l) => <span className="font-medium text-heading">{l.target_key}</span> },
                { head: 'Op', num: true, cell: (l) => l.op_no ?? '-' },
                { head: 'Version', cell: (l) => linkVersionText(l) },
                { head: 'Note', cell: (l) => l.note || '-' },
                ...(edit ? [{ head: 'Link actions', cell: (l: RegistryLink) => <RemoveLink link={l} onDone={changed} /> }] : []),
              ]} />
          ) : <Nothing>This document is not linked to anything yet.</Nothing>}
        </div>

        {edit ? (
          <>
            <UploadVersionForm documentId={d.id} onDone={changed} />
            <AddLinkForm detail={detail} kinds={kinds} onDone={changed} />
          </>
        ) : (
          <p className={NOTE} data-read-only="">You can read and download the documents. Adding, approving and linking are for administrators.</p>
        )}
      </section>
    </Card>
  )
}

// ------------------------------------------------------------------------------------------------ the page

export default function RegistryPage({ canEdit, doc = 0, q = '', type = '', status = '', link = '' }: RegistryPageProps) {
  const { navigate } = useRouter()
  const to: RegistryTo = { q, type, status, link }
  const key = `registry|${q}|${type}|${status}|${link}`
  const list = useReply(() => registryApi.list({
    q: q || undefined, type: (type || undefined) as RegistryDocType | undefined,
    status: (status || undefined) as RegistryStatus | undefined, kind: (link || undefined) as RegistryTargetKind | undefined,
  }), key, "The documents can't be read right now.")
  const [creating, setCreating] = useState(false)
  const reply = list.value ?? list.last
  const edit = canEdit && (reply?.can_edit ?? true)
  const synthetic = !!reply?.documents.some((d) => d.synthetic)

  return (
    <section aria-label="Document registry" className="ui-scope @container flex min-w-0 flex-col gap-4" data-registry="">
      <p className="m-0 text-[13px] leading-relaxed text-muted-foreground">
        Production documents - drawings, STEP models, specifications, work instructions, test reports, certificates and
        more - with every version kept and what each one belongs to. The Administration "Documents" page is a different
        thing: the PDFs the assistant reads.
      </p>
      {synthetic && <DemoNote />}
      {doc ? (
        <DocumentDetailView docId={doc} canEdit={canEdit} kinds={reply?.target_kinds ?? []} back={registryPath(to)} onChanged={list.retry} />
      ) : (
        <>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <Filters key={key} to={to} reply={reply} />
            {edit && !creating && reply && (
              <Button type="button" size="sm" onClick={() => setCreating(true)}><Plus aria-hidden="true" />New document</Button>
            )}
          </div>
          {edit && creating && reply && (
            <NewDocumentForm reply={reply} onCancel={() => setCreating(false)}
              onMade={(d) => { setCreating(false); list.retry(); navigate(registryPath({ ...to, doc: d.document.id })) }} />
          )}
          {list.error ? (
            <ErrorBox action={<Button type="button" variant="outline" size="xs" onClick={list.retry}>Try again</Button>}>{list.error}</ErrorBox>
          ) : !reply ? (
            <>
              <span className="sr-only" role="status">Loading the documents…</span>
              <Skeleton className="h-64 w-full rounded-xl" aria-hidden="true" />
            </>
          ) : (
            <div className={cn('flex min-w-0 flex-col gap-2 transition-opacity', list.busy && 'opacity-60')} aria-busy={list.busy || undefined}>
              <p className="m-0 text-[12.5px] text-muted-foreground" role="status">
                {reply.total.toLocaleString('en-IN')} {reply.total === 1 ? 'document' : 'documents'}
                {reply.truncated ? ` - the newest ${reply.documents.length} are listed; search or filter to find the others.` : ''}
              </p>
              {reply.documents.length ? (
                <RowsTable label="Documents" rows={reply.documents} rowKey={(d) => String(d.id)} limit={25}
                  rowProps={(d) => ({ 'data-doc': d.doc_no })}
                  columns={[
                    { head: 'Number', cell: (d) => <Link to={registryPath({ ...to, doc: d.id })} className={LINK}>{d.doc_no}</Link> },
                    { head: 'Title', cell: (d) => <span className="block min-w-[160px]">{d.title}{d.synthetic && <Badge variant="warning" className="ml-1">Demo placeholder</Badge>}</span> },
                    { head: 'Type', cell: (d) => d.doc_type_label },
                    { head: 'Status', cell: (d) => <Badge variant={statusVariant(d.status)}>{d.status}</Badge> },
                    { head: 'Latest version', cell: (d) => (d.latest_version ? `v${d.latest_version.version_no} ${d.latest_version.status}` : '-') },
                    { head: 'Effective from', cell: (d) => stampText(d.approved_version?.effective_from) },
                    { head: 'Owner role', cell: (d) => d.owner_role || '-' },
                    { head: 'Links', num: true, cell: (d) => d.link_count ?? 0 },
                  ]} />
              ) : <Nothing>No document matches these filters.</Nothing>}
            </div>
          )}
        </>
      )}
    </section>
  )
}
