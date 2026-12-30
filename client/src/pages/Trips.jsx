import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, errorText } from '../api'
import { rupees } from '../format'

export default function Trips() {
  const [trips, setTrips] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api
      .get('/api/trips')
      .then(({ data }) => setTrips(data))
      .catch((e) => setError(errorText(e)))
  }, [])

  if (error) return <p className="error">{error}</p>
  if (!trips) return <p className="muted">Loading…</p>

  return (
    <>
      <h1>My trips</h1>
      {trips.length === 0 && (
        <p>
          No trips yet. <Link to="/">Plan your first one.</Link>
        </p>
      )}
      {trips.map(({ id, trip }) => (
        <Link key={id} to={`/trips/${id}`} className="card row">
          <strong>
            {trip.source} → {trip.destination}
          </strong>
          <span className="muted">
            {trip.start_date} · {trip.members} travellers · {rupees(trip.budget_inr)}
          </span>
        </Link>
      ))}
    </>
  )
}
