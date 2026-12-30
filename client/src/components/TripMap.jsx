import { CircleMarker, MapContainer, Polyline, Popup, TileLayer } from 'react-leaflet'
import { dayColour } from '../format'

export default function TripMap({ days, stay }) {
  const home = [stay.lat, stay.lon]
  const all = [home, ...days.flatMap((d) => d.places.map((p) => [p.lat, p.lon]))]

  return (
    <MapContainer
      className="map"
      scrollWheelZoom={false}
      {...(all.length > 1 ? { bounds: all, boundsOptions: { padding: [30, 30] } } : { center: home, zoom: 12 })}
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <CircleMarker center={home} radius={9} pathOptions={{ color: '#111827', fillOpacity: 1 }}>
        <Popup>{stay.name}</Popup>
      </CircleMarker>
      {days.map((day) => (
        <div key={day.day}>
          {day.places.length > 0 && (
            <Polyline
              positions={[home, ...day.places.map((p) => [p.lat, p.lon]), home]}
              pathOptions={{ color: dayColour(day.day), weight: 2, dashArray: '6 6' }}
            />
          )}
          {day.places.map((p) => (
            <CircleMarker
              key={p.name}
              center={[p.lat, p.lon]}
              radius={8}
              pathOptions={{ color: dayColour(day.day), fillOpacity: 0.8 }}
            >
              <Popup>
                Day {day.day}: {p.name}
              </Popup>
            </CircleMarker>
          ))}
        </div>
      ))}
    </MapContainer>
  )
}
