import { useState } from 'react'
import { api, errorText } from '../api'
import logo from '../assets/logo-small.png'
import { useAuth } from '../store'

export default function Auth() {
  const login = useAuth((s) => s.login)
  const [isNew, setIsNew] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const fields = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post(`/api/auth/${isNew ? 'register' : 'login'}`, fields)
      login(data.access_token)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="auth card">
      <img className="auth-logo" src={logo} alt="YatraMitra" width="160" height="160" />
      <h1>{isNew ? 'Create your account' : 'Welcome back'}</h1>
      <p className="muted">Plan trips within India, day by day, within your budget.</p>
      <form onSubmit={submit}>
        {isNew && (
          <label>
            Name
            <input name="name" required maxLength={80} autoComplete="name" />
          </label>
        )}
        <label>
          Email
          <input name="email" type="email" required autoComplete="email" />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            required
            minLength={isNew ? 8 : 1}
            autoComplete={isNew ? 'new-password' : 'current-password'}
          />
        </label>
        {error && <p className="error">{error}</p>}
        <button disabled={busy}>{busy ? 'Please wait…' : isNew ? 'Sign up' : 'Log in'}</button>
      </form>
      <button type="button" className="link" onClick={() => setIsNew(!isNew)}>
        {isNew ? 'I already have an account' : 'Create a new account'}
      </button>
    </section>
  )
}
