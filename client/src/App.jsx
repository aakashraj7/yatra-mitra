import { Link, Navigate, NavLink, Route, Routes } from 'react-router-dom'
import logo from './assets/logo-small.png'
import Auth from './pages/Auth'
import Planner from './pages/Planner'
import Trip from './pages/Trip'
import Trips from './pages/Trips'
import { useAuth } from './store'

export default function App() {
  const { token, logout } = useAuth()

  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">
          <img src={logo} alt="" width="40" height="40" />
          Yatra<span>Mitra</span>
        </Link>
        {token && (
          <nav>
            <NavLink to="/" end>
              Plan a trip
            </NavLink>
            <NavLink to="/trips">My trips</NavLink>
            <button type="button" className="link" onClick={logout}>
              Log out
            </button>
          </nav>
        )}
      </header>
      <main>
        {token ? (
          <Routes>
            <Route path="/" element={<Planner />} />
            <Route path="/trips" element={<Trips />} />
            <Route path="/trips/:id" element={<Trip />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        ) : (
          <Auth />
        )}
      </main>
    </>
  )
}
