// The 18-Dec owner rule: no demo / simulated / synthetic words in a server text the page chat or the guided chain show
// (19-Dec: these checks moved here with cleanText from the removed Analytics & ML Insights page's tests).
import { describe, expect, it } from 'vitest'
import { cleanText } from './cleanText'

describe('cleanText', () => {
  it('takes the demo / simulated / synthetic words out of server texts', () => {
    expect(cleanText('All products (demo records)')).toBe('All products')
    expect(cleanText('Electric motor 7.5 kW (synthetic item)')).toBe('Electric motor 7.5 kW')
    expect(cleanText('5,943 of 5,959 demo shipments are delivered.')).toBe('5,943 of 5,959 shipments are delivered.')
    expect(cleanText('Real revenue minus the calibrated demo cost')).toBe('Real revenue minus the calibrated cost')
    expect(cleanText('On 21 held-out runs of simulated machine data.')).toBe('On 21 held-out runs of machine data.')
    expect(cleanText('Inspections, non-conformances (demo) and credit notes (real)')).toBe('Inspections, non-conformances and credit notes (real)')
    expect(cleanText(null)).toBe('')
  })
})
