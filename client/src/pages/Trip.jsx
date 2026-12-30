import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, errorText } from '../api'
import BudgetChart from '../components/BudgetChart'
import Chat from '../components/Chat'
import TripMap from '../components/TripMap'
import { dayColour, duration, prettyDate, rupees } from '../format'

const SOURCES = {
  estimated: 'estimated',
  web_search: 'from a web page',
  serpapi_google_flights: 'Google Flights',
  travelpayouts_recent_fare: 'recently seen fare',
}

function Journey({ title, options }) {
  return (
    <div>
      <h3>{title}</h3>
      {options.map((o, i) => (
        <div key={o.mode} className={`card option ${i === 0 ? 'chosen' : ''}`}>
          <div>
            <strong>{o.mode.toUpperCase()}</strong> {o.name}
            {i === 0 && <span className="tag">Used in budget</span>}
            <div className="muted">
              {o.departure && `Leaves ${o.departure.replace('T', ' ').slice(0, 16)} · `}
              {duration(o.duration_minutes)}
            </div>
          </div>
          <div className="price">
            {rupees(o.price_inr)}
            <div className="muted">{SOURCES[o.price_source] ?? o.price_source}, per adult</div>
          </div>
        </div>
      ))}
    </div>
  )
}

export default function Trip() {
  const { id } = useParams()
  const [saved, setSaved] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api
      .get(`/api/trips/${id}`)
      .then(({ data }) => setSaved(data))
      .catch((e) => setError(errorText(e)))
  }, [id])

  if (error) return <p className="error">{error}</p>
  if (!saved) return <p className="muted">Loading…</p>

  const { trip, plan } = saved
  const { budget, days } = plan
  const stay = plan.hotels[0] ?? { ...plan.destination, name: trip.destination }

  return (
    <>
      <h1>
        {trip.source} → {trip.destination}
      </h1>
      <p className="muted">
        {days.length} days · {trip.members} travellers · budget {rupees(trip.budget_inr)}
      </p>
      <p className="muted">Planned for: {plan.destination.name}</p>
      <p className={`banner ${budget.over_budget ? 'over' : 'under'}`}>
        Estimated cost {rupees(budget.total)}.{' '}
        {budget.over_budget
          ? `${rupees(-budget.remaining)} over budget.`
          : `${rupees(budget.remaining)} to spare.`}
      </p>
      {plan.feasibility_warnings.length > 0 && (
        <ul className="notice">
          {plan.feasibility_warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}

      <Chat key={id} tripId={id} onChange={setSaved} />

      <h2>Day by day</h2>
      {days.map((day) => (
        <article key={day.day} className="card day" style={{ borderLeftColor: dayColour(day.day) }}>
          <h3>
            Day {day.day} · {prettyDate(day.date)}
          </h3>
          {day.weather && (
            <p className="muted">
              {Math.round(day.weather.min_c)}–{Math.round(day.weather.max_c)}°C,{' '}
              {day.weather.rain_chance}% chance of rain
            </p>
          )}
          {day.places.length === 0 ? (
            <p>Free day.</p>
          ) : (
            <>
              <ol>
                {day.places.map((p) => (
                  <li key={p.name}>
                    <strong>{p.name}</strong>
                    <div className="muted">{p.address}</div>
                  </li>
                ))}
              </ol>
              <p className="muted">
                About {duration(day.travel_minutes)} on the road ({day.travel_km} km)
                {day.times_estimated && ', partly estimated'}
              </p>
            </>
          )}
        </article>
      ))}

      <h2>Map</h2>
      <TripMap days={days} stay={stay} />
      <p className="muted">Dashed lines show the order of visits, not the road route.</p>

      <h2>Getting there and back</h2>
      <Journey title="Going" options={plan.transport.outbound} />
      <Journey title="Returning" options={plan.transport.return} />

      <h2>Where to stay</h2>
      {plan.hotels.length === 0 && <p>No hotels found near the town centre.</p>}
      {plan.hotels.map((h) => (
        <div key={h.name} className="card">
          <strong>{h.name}</strong>
          <div className="muted">{h.address}</div>
        </div>
      ))}

      <h2>Budget</h2>
      <BudgetChart budget={budget} />
      <p className="muted">{plan.note}</p>
    </>
  )
}
