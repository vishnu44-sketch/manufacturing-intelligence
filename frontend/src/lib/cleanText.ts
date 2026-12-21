// 18-Dec owner rule: no demo / simulated / synthetic words in the UI. 19-Dec: moved here unchanged from the removed
// Analytics & ML Insights page's parts (the page chat and the Knowledge graph's guided chain use it).

/** Takes "(demo records)", "(synthetic item)" out and the word before a noun ("demo shipments" -> "shipments"); the
 *  server should not send them either. */
export function cleanText(text: string | null | undefined): string {
  if (!text) return ''
  return text
    .replace(/\s*\((?:[^()]*\b(?:demo|simulated|synthetic)\b[^()]*)\)/gi, '')
    .replace(/\b(?:demo|simulated|synthetic)\s+(?:data\s+)?/gi, '')
    .replace(/\b(?:demo|simulated|synthetic)\b/gi, '')
    .replace(/\s{2,}/g, ' ')
    .replace(/\s+([.,;:])/g, '$1')
    .trim()
}
