// 10-Dec: the AI's questions of the day as the tests' fake server gives them (GET /api/suggestions) - the start
// screen's cards and ML questions and the ML Dashboard's "Ask about this" read them.
import type { Suggestions } from '../types'

export const DAY: Suggestions = {
  day: '2026-12-10', fresh: true, making: false,
  starters: {
    sales: 'What were net sales for each month from Apr 2026 to Oct 2026?',
    customers: 'Who are the top 5 customers by net sales this FY?',
    orders: 'How many open sales orders are pending as of today?',
    stock: 'Which raw materials have the lowest stock cover?',
  },
  ml: {
    forecast: 'What is the ML sales forecast for Dec 2026 and Jan 2027?',
    risk: 'Which customers does the model flag as at risk of stopping?',
    segments: 'What customer groups did the latest ML run make?',
    cross_sell: 'What should we suggest to buyers of FG01289?',
    reorder: 'Which raw material should be reordered first?',
  },
  examples: ['Show the net sales trend from Apr 2026 to Oct 2026.'],
}

export const SUGGESTIONS = { '/api/suggestions': { body: DAY } }
