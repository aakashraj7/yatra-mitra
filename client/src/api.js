import axios from 'axios'
import { useAuth } from './store'

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:8000',
  timeout: 120000,
})

api.interceptors.request.use((config) => {
  const { token } = useAuth.getState()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(undefined, (error) => {
  // An expired login sends the user back to the sign-in page.
  if (error.response?.status === 401 && useAuth.getState().token) useAuth.getState().logout()
  return Promise.reject(error)
})

export function errorText(error) {
  const detail = error.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((d) => `${d.loc?.at(-1)}: ${d.msg}`).join('. ')
  }
  return 'Could not reach the server. Check that it is running.'
}
