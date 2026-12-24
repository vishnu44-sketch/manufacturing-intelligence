// 24-Dec: "New tables" on the Documents page (staff): the tables of the company database the Assistant has no note
// for, the AI's draft note, approve / reject / remove, and hide / unhide (a table the admin does not want in the
// list - nothing changes for the Assistant) (portal/new_tables_api.py). The shared request helper of api.ts
// does the cookies, the CSRF token and turns a 400 / 404 / 503 into an ApiError with the server's message.
import { request } from './api'

export interface TableNote {
  table: string
  note: string
  status: 'draft' | 'approved' | 'rejected' | 'removed'
  in_notes: boolean // its piece is in the Assistant's notes now
  ai: boolean       // the draft was written by the AI
  by: string
  at: string
}

export interface TableNotes {
  approved: TableNote[]
  drafts: TableNote[]
  leaving: TableNote[] // removed, but still to be taken out of the Assistant's notes
}

export interface NewTable {
  table: string
  columns: number
  can_add: boolean
  why_not: string
  status: '' | 'draft' | 'rejected' | 'removed'
  note: string // the kept draft, when there is one
  by: string   // in `hidden`: who hid it
  at: string
}

export interface NewTablesCheck {
  tables: NewTable[]   // without a note and not hidden
  hidden: NewTable[]   // without a note, hidden from the list by an admin
  gone: string[] // approved tables that are no longer in the database
  table_count: number
}

export const newTablesApi = {
  notes: () => request<TableNotes>('GET', '/api/new-tables'),
  check: () => request<NewTablesCheck>('GET', '/api/new-tables/check'),
  // ONE AI call: a draft from the table's columns and its first rows (ai false: the blank form to fill in by hand)
  draft: (table: string) => request<{ note: TableNote; ai: boolean; message: string }>('POST', '/api/new-tables/draft', { table }),
  approve: (table: string, note: string) =>
    request<{ note: TableNote; loaded: boolean; message: string }>('POST', '/api/new-tables/approve', { table, note }),
  reject: (table: string) => request<{ message: string }>('POST', '/api/new-tables/reject', { table }),
  // only the list: nothing changes for the Assistant
  hide: (table: string) => request<{ table: string; message: string }>('POST', '/api/new-tables/hide', { table }),
  hideAll: (tables: string[]) =>
    request<{ hidden: string[]; message: string }>('POST', '/api/new-tables/hide-all', { tables }),
  unhide: (table: string) => request<{ table: string; message: string }>('POST', '/api/new-tables/unhide', { table }),
  remove: (table: string) =>
    request<{ note: TableNote; unloaded: boolean; message: string }>('POST', '/api/new-tables/remove', { table }),
  // try again: load an approved note, or take out a removed one
  load: (table: string) => request<{ note: TableNote; loaded: boolean; message: string }>('POST', '/api/new-tables/load', { table }),
}
