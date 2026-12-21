// The sign-in page (/login, and any page while signed out). 21-Dec redesign: one white card on a dark-blue page.
// Left: the brand side - a blue panel with a bowed edge and soft spheres (LoginArt.tsx) behind the mark, the company's
// name, a welcome and what the app is for. Right: the form (user ID, password with show / hide, Sign in). On a phone
// the brand side is a short band above the form. With Motion the panel sweeps in, the spheres drift slowly and the
// form slides in; nothing moves for people who asked for less motion. Staff accounts are made by the administrator:
// there is no sign-up. It signs in through POST /api/login (a session cookie). Styles: login.css.
import { type FormEvent, useState } from 'react'
import { motion } from 'motion/react'
import { Eye, EyeOff, LockKeyhole, UserRound } from 'lucide-react'
import { ApiError, api } from '../api'
import { wantsMotion } from '../charts/chartOption'
import { APP_NAME, APP_SUBTITLE, LOGIN_FOOTER_TEXT } from '../lib/brand'
import BrandMark from './BrandMark'
import LoginArt from './LoginArt'
import './login.css'

const EASE: [number, number, number, number] = [0.22, 1, 0.36, 1]

export default function Login({ onSignedIn }: { onSignedIn: () => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [moving] = useState(wantsMotion) // read once: the setting rarely changes while the page is open

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await api.login(username, password)
      onSignedIn()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Signing in did not work - please try again.')
      setBusy(false)
    }
  }

  return (
    <div className="sl-page" data-motion={moving ? 'on' : 'off'}>
      <main className="sl-card">
        <section className="sl-brand" aria-label={APP_NAME}>
          <LoginArt moving={moving} />
          <div className="sl-brand-top">
            <BrandMark size={42} />
            <div className="sl-brand-text">
              <div className="sl-name">{APP_NAME}</div>
              <div className="sl-sub">{APP_SUBTITLE}</div>
            </div>
          </div>
          <motion.div className="sl-brand-body" initial={moving ? { opacity: 0, y: 14 } : false}
                      animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, delay: 0.3, ease: EASE }}>
            <h1 className="sl-welcome">Welcome back</h1>
            <p className="sl-tagline">Sales, production and lifecycle insight in one place</p>
            <p className="sl-text">
              Ask about your sales, orders, stock and company documents - in plain English.
            </p>
          </motion.div>
        </section>

        <motion.section className="sl-form-side" aria-labelledby="sl-title"
                        initial={moving ? { opacity: 0, x: 24 } : false} animate={{ opacity: 1, x: 0 }}
                        transition={{ duration: 0.55, delay: 0.2, ease: EASE }}>
          <div className="sl-form-inner">
            <h2 className="sl-title" id="sl-title">Sign in</h2>
            <p className="sl-lead">Use the user ID and password from your administrator.</p>

            {error && (
              <div className="errbox sl-error" role="alert">
                {error}
              </div>
            )}

            <form onSubmit={submit} className="sl-form">
              <div>
                <label className="sl-label" htmlFor="id_username">User ID</label>
                <div className="sl-control">
                  <UserRound className="sl-icon" size={17} strokeWidth={1.9} aria-hidden="true" />
                  <input type="text" id="id_username" className="sl-input" autoFocus autoComplete="username" required
                         value={username} placeholder="Enter your user ID"
                         onChange={(e) => setUsername(e.target.value)} />
                </div>
              </div>
              <div>
                <label className="sl-label" htmlFor="id_password">Password</label>
                <div className="sl-control">
                  <LockKeyhole className="sl-icon" size={17} strokeWidth={1.9} aria-hidden="true" />
                  <input type={showPassword ? 'text' : 'password'} id="id_password" className="sl-input has-toggle"
                         autoComplete="current-password" required value={password} placeholder="Enter your password"
                         onChange={(e) => setPassword(e.target.value)} />
                  <button type="button" className="sl-toggle" aria-controls="id_password"
                          aria-label={showPassword ? 'Hide password' : 'Show password'}
                          onClick={() => setShowPassword((shown) => !shown)}>
                    {showPassword
                      ? <EyeOff size={15} strokeWidth={2} aria-hidden="true" />
                      : <Eye size={15} strokeWidth={2} aria-hidden="true" />}
                    <span aria-hidden="true">{showPassword ? 'Hide' : 'Show'}</span>
                  </button>
                </div>
              </div>
              <button type="submit" className={`btn primary block sl-submit${busy ? ' loading' : ''}`} disabled={busy}>
                {busy && <span className="spin" />}Sign in
              </button>
            </form>

            <div className="sl-note">
              Authorised users only. For access or a new password, contact your administrator.
            </div>
          </div>
        </motion.section>
      </main>
      <footer className="sl-foot">© {new Date().getFullYear()} {LOGIN_FOOTER_TEXT}</footer>
    </div>
  )
}
