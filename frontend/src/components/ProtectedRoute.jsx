import { Navigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

/**
 * Route guard.
 *
 * `adminOnly` keeps employees out of admin screens so they don't click into a
 * guaranteed 403. This is a UX affordance ONLY — the backend enforces the same
 * rule on every endpoint, and that is what actually protects the data. Never
 * treat this component as a security boundary.
 */
export default function ProtectedRoute({ children, adminOnly = false, roles = null }) {
  const token = localStorage.getItem('token')
  const { user } = useAuth()

  if (!token) return <Navigate to="/login" replace />
  if (adminOnly && user?.role !== 'admin') return <Navigate to="/dashboard" replace />
  if (roles && !roles.includes(user?.role)) return <Navigate to="/dashboard" replace />

  return children
}
