// The sign-in page (21-Dec redesign): it gets the CSRF cookie first, posts the user and password as JSON with the
// X-CSRFToken header, and shows the friendly message when they do not match. The brand side (name, welcome, the
// curved panel with 3 spheres, hidden from screen readers), the show / hide password button, no sign-up, the company
// footer line, and both motion paths (moving, and less motion asked for) render without errors.
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { APP_NAME, LOGIN_FOOTER_TEXT } from '../lib/brand'
import { fakeFetch } from '../test/fakeFetch'
import Login from './Login'

const JSON_HEAD = { 'Content-Type': 'application/json' }

function fill(username: string, password: string) {
  fireEvent.change(screen.getByLabelText('User ID'), { target: { value: username } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
}

/** A browser that answers the reduced-motion question (jsdom has no matchMedia: by default nothing moves). */
function mediaSays(reduce: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: reduce && query.includes('reduce'), media: query, onchange: null,
    addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia
}

afterEach(() => {
  delete (window as Partial<Window>).matchMedia
})

describe('Login', () => {
  it('signs in with the CSRF token and tells the app', async () => {
    const fetch = fakeFetch({
      '/api/csrf': { body: { csrfToken: 'token-123' } },
      '/api/login': { body: { username: 'asha', is_staff: false, csrfToken: 'token-456' } },
    })
    const onSignedIn = vi.fn()

    render(<Login onSignedIn={onSignedIn} />)
    fill('asha', 'Test-pass-123')

    await waitFor(() => expect(onSignedIn).toHaveBeenCalledTimes(1))
    const [url, init] = fetch.mock.calls[fetch.mock.calls.length - 1]
    expect(url).toBe('/api/login')
    expect(init).toMatchObject({ method: 'POST', credentials: 'include' })
    expect((init!.headers as Record<string, string>)['X-CSRFToken']).toBe('token-123')
    expect(JSON.parse(init!.body as string)).toEqual({ username: 'asha', password: 'Test-pass-123' })
  })

  it('shows the message when the user and password do not match', async () => {
    fakeFetch({
      '/api/csrf': { body: { csrfToken: 'token-123' } },
      '/api/login': { status: 400, body: { detail: 'User ID and password did not match - please try again.' } },
    })
    const onSignedIn = vi.fn()

    render(<Login onSignedIn={onSignedIn} />)
    fill('asha', 'wrong')

    expect(await screen.findByRole('alert')).toHaveTextContent('did not match')
    expect(onSignedIn).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Sign in' })).not.toBeDisabled() // can try again
  })

  it('is busy while signing in (one request, the button disabled)', async () => {
    let answer: (value: Response) => void = () => {}
    const fetch = vi.fn((url: string) => url === '/api/csrf'
      ? Promise.resolve(new Response(JSON.stringify({ csrfToken: 't' }), { status: 200, headers: JSON_HEAD }))
      : new Promise<Response>((resolve) => { answer = resolve }))
    vi.stubGlobal('fetch', fetch)
    const onSignedIn = vi.fn()

    render(<Login onSignedIn={onSignedIn} />)
    fill('asha', 'Test-pass-123')

    await waitFor(() => expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled())
    fireEvent.submit(screen.getByRole('button', { name: 'Sign in' }).closest('form')!) // a second Enter: ignored
    answer(new Response(JSON.stringify({ username: 'asha', is_staff: false }), { status: 200, headers: JSON_HEAD }))
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledTimes(1))
    expect(fetch.mock.calls.filter(([url]) => url === '/api/login')).toHaveLength(1)
  })

  it('has the brand side, the form, the company footer and no sign-up', () => {
    const { container } = render(<Login onSignedIn={vi.fn()} />)

    expect(screen.getByRole('heading', { level: 1, name: 'Welcome back' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: APP_NAME })).toHaveTextContent(APP_NAME)
    expect(screen.getByText('Sales, production and lifecycle insight in one place')).toBeInTheDocument()
    expect(screen.getByLabelText('User ID')).toHaveAttribute('autocomplete', 'username')
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'current-password')

    const art = container.querySelector('[data-slot="login-art"]')
    expect(art).toHaveAttribute('aria-hidden', 'true')
    expect(art!.querySelectorAll('[data-part="sphere"]')).toHaveLength(3)
    expect(art!.querySelectorAll('path').length).toBeGreaterThanOrEqual(2) // the side panel and the phone band

    const footer = screen.getByRole('contentinfo')
    expect(footer).toHaveTextContent(`© ${new Date().getFullYear()} ${LOGIN_FOOTER_TEXT}`)
    expect(document.body.textContent).not.toMatch(/create account|sign up|register|demo|simulated|synthetic/i)
  })

  it('shows and hides the password', () => {
    render(<Login onSignedIn={vi.fn()} />)
    const password = screen.getByLabelText('Password')
    expect(password).toHaveAttribute('type', 'password')

    fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(password).toHaveAttribute('type', 'text')

    fireEvent.click(screen.getByRole('button', { name: 'Hide password' }))
    expect(password).toHaveAttribute('type', 'password')
    // the toggle is not a submit button: Enter in a field still signs in through the form
    expect(screen.getByRole('button', { name: 'Show password' })).toHaveAttribute('type', 'button')
  })

  it('draws everything in place when less motion is asked for', () => {
    mediaSays(true)
    const { container } = render(<Login onSignedIn={vi.fn()} />)

    expect(container.querySelector('[data-motion]')).toHaveAttribute('data-motion', 'off')
    expect(container.querySelectorAll('[data-part="sphere"]')).toHaveLength(3)
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('animates when motion is fine, and the form still works', async () => {
    mediaSays(false)
    fakeFetch({
      '/api/csrf': { body: { csrfToken: 'token-123' } },
      '/api/login': { body: { username: 'asha', is_staff: false } },
    })
    const onSignedIn = vi.fn()
    const { container } = render(<Login onSignedIn={onSignedIn} />)

    expect(container.querySelector('[data-motion]')).toHaveAttribute('data-motion', 'on')
    fill('asha', 'Test-pass-123')
    await waitFor(() => expect(onSignedIn).toHaveBeenCalledTimes(1))
  })
})
