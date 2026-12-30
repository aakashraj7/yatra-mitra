import { useEffect, useRef, useState } from 'react'
import { api, errorText } from '../api'

export default function Chat({ tripId, onChange }) {
  const [messages, setMessages] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const list = useRef(null)

  // Keep the newest message in view.
  useEffect(() => {
    list.current.scrollTop = list.current.scrollHeight
  }, [messages])

  useEffect(() => {
    api
      .get(`/api/trips/${tripId}/chat`)
      .then(({ data }) => setMessages(data))
      .catch((e) => setError(errorText(e)))
  }, [tripId])

  async function send(event) {
    event.preventDefault()
    const message = text.trim()
    if (message.length < 2) return
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post(`/api/trips/${tripId}/chat`, { message })
      setMessages((old) => [...old, { role: 'user', text: message }, { role: 'assistant', text: data.reply }])
      setText('')
      onChange(data)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <h3>Change this plan</h3>
      <div className="chat" aria-live="polite" ref={list}>
        {messages.map((m, i) => (
          <p key={i} className={`bubble ${m.role}`}>
            {m.text}
          </p>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      <form className="chat-form" onSubmit={send}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={500}
          aria-label="What should change?"
          placeholder="Find a cheaper hotel, or remove the last place on day 2"
        />
        <button disabled={busy}>{busy ? 'Working…' : 'Send'}</button>
      </form>
    </section>
  )
}
