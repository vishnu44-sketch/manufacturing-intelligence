// Vitest: the Testing Library matchers (toBeInTheDocument ...) and a clean page, address and fetch after
// each test. jsdom has no window.scrollTo: a quiet stand-in.
import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { forgetModels } from '../components/AskThread'
import { forgetGraphPage } from '../components/graphData'
import { forgetSuggestions } from '../suggestions'

window.scrollTo = () => {}
// findBy / waitFor wait up to 3 s (not 1 s): with all tests running at once the lazy pages and charts load slower
configure({ asyncUtilTimeout: 3000 })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  window.history.replaceState(null, '', '/')
  document.body.className = ''
  forgetGraphPage() // each test starts with an empty Knowledge graph page
  forgetModels() // and asks for the models list again (the administrators' model pill)
  forgetSuggestions() // 10-Dec: and the AI's questions of the day
  window.localStorage.clear() // the small menu, the hidden details panel
})
