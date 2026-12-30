import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, errorText } from '../api'

const EMPTY = {
  source: '',
  destination: '',
  start_date: '',
  end_date: '',
  members: '',
  budget_inr: '',
  category: '',
  travel_mode: '',
  stay_tier: '',
  priority: '',
}

const CHOICES = {
  category: ['family', 'honeymoon', 'friends', 'solo', 'business', 'educational', 'adventure'],
  travel_mode: ['any', 'train', 'bus', 'flight'],
  stay_tier: ['budget', 'comfort', 'luxury'],
  priority: ['budget', 'balanced', 'comfort'],
}

const DAY_MS = 86400000
const isoDate = (date) => date.toLocaleDateString('en-CA')
const addDays = (iso, days) => isoDate(new Date(new Date(`${iso}T00:00:00`).getTime() + days * DAY_MS))

export default function Planner() {
  const navigate = useNavigate()
  const [today] = useState(() => isoDate(new Date()))
  const [form, setForm] = useState(EMPTY)
  // What the prompt reader found, including details the form has no box for.
  const [known, setKnown] = useState(null)
  const [prompt, setPrompt] = useState('')
  const [missing, setMissing] = useState([])
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  function set(name, value) {
    setForm((old) => {
      const next = { ...old, [name]: value }
      // A trip length from the prompt fills in the return date.
      if (name === 'start_date' && value && !old.end_date && known?.duration_days) {
        next.end_date = addDays(value, known.duration_days - 1)
      }
      return next
    })
  }

  async function readPrompt(event) {
    event.preventDefault()
    setBusy('read')
    setError('')
    try {
      const { data } = await api.post('/api/trips/parse-prompt', { prompt, known })
      setKnown(data.trip)
      setMissing(data.missing_fields)
      setForm((old) => {
        const next = { ...old }
        for (const key of Object.keys(EMPTY)) if (data.trip[key]) next[key] = data.trip[key]
        if (next.start_date && !next.end_date && data.trip.duration_days) {
          next.end_date = addDays(next.start_date, data.trip.duration_days - 1)
        }
        return next
      })
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy('')
    }
  }

  async function plan(event) {
    event.preventDefault()
    const body = { ...known }
    for (const [key, value] of Object.entries(form)) body[key] = value === '' ? null : value
    body.members = Number(form.members)
    body.budget_inr = Number(form.budget_inr)
    body.duration_days = (new Date(form.end_date) - new Date(form.start_date)) / DAY_MS + 1
    setBusy('plan')
    setError('')
    try {
      const { data } = await api.post('/api/trips/generate', body)
      navigate(`/trips/${data.id}`)
    } catch (e) {
      setError(errorText(e))
      setBusy('')
    }
  }

  const input = (name, label, props) => (
    <label>
      {label}
      <input value={form[name]} onChange={(e) => set(name, e.target.value)} required {...props} />
    </label>
  )

  const select = (name, label) => (
    <label>
      {label}
      <select value={form[name]} onChange={(e) => set(name, e.target.value)}>
        <option value="">No preference</option>
        {CHOICES[name].map((choice) => (
          <option key={choice} value={choice}>
            {choice[0].toUpperCase() + choice.slice(1)}
          </option>
        ))}
      </select>
    </label>
  )

  return (
    <>
      <h1>Where to next?</h1>
      <form className="card" onSubmit={readPrompt}>
        <label>
          Describe your trip
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            rows={2}
            required
            minLength={3}
            maxLength={1000}
            placeholder="3 days in Madurai from Chennai for 4 of us, under ₹20,000"
          />
        </label>
        <button className="secondary" disabled={Boolean(busy)}>
          {busy === 'read' ? 'Reading…' : 'Fill the form for me'}
        </button>
        {missing.length > 0 && (
          <p className="notice">Still needed: {missing.join(', ')}. Add it below.</p>
        )}
        {known && missing.length === 0 && !form.start_date && (
          <p className="notice">Pick a start date below to finish.</p>
        )}
      </form>

      <form className="card" onSubmit={plan}>
        <div className="grid">
          {input('source', 'From', { placeholder: 'Chennai' })}
          {input('destination', 'To', { placeholder: 'Madurai' })}
          {input('start_date', 'Start date', { type: 'date', min: today })}
          {input('end_date', 'Return date', {
            type: 'date',
            min: form.start_date || today,
            max: form.start_date ? addDays(form.start_date, 13) : undefined,
          })}
          {input('members', 'Travellers', { type: 'number', min: 1, max: 100 })}
          {input('budget_inr', 'Total budget (₹)', { type: 'number', min: 1 })}
          {select('category', 'Trip type')}
          {select('travel_mode', 'Travel by')}
          {select('stay_tier', 'Stay')}
          {select('priority', 'What matters most')}
        </div>
        {error && <p className="error">{error}</p>}
        <button disabled={Boolean(busy)}>
          {busy === 'plan' ? 'Planning your trip… this can take half a minute' : 'Plan my trip'}
        </button>
      </form>
    </>
  )
}
