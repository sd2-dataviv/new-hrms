import { Component } from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

/* Phase 10 A: a crash inside one page shows this instead of a blank screen.
 * The rest of the app (menu, header) keeps working; "Try again" re-renders the
 * page, and navigating elsewhere resets it (Layout keys it by the path). */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null, ref: null }
  }

  static getDerivedStateFromError(error) {
    return { error, ref: Math.random().toString(36).slice(2, 10) }
  }

  componentDidCatch(error, info) {
    // Logged with a reference the person can quote; never shown raw to them
    console.error(`[HRMS] page error, reference ${this.state.ref}:`, error, info?.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="max-w-lg mx-auto mt-16 card p-6 text-center space-y-3" role="alert" data-testid="page-error">
        <AlertTriangle className="mx-auto text-amber-500" size={32} />
        <h2 className="text-lg font-semibold text-slate-900">This page ran into a problem</h2>
        <p className="text-sm text-slate-600">
          Your data is safe. Try again; if it keeps happening, tell HR support the reference below.
        </p>
        <p className="text-xs text-slate-400">Reference: <span className="font-mono" dir="ltr">{this.state.ref}</span></p>
        <div className="flex justify-center gap-2">
          <button type="button" className="btn-primary" onClick={() => this.setState({ error: null, ref: null })}>
            <RotateCcw size={15} /> Try again
          </button>
          <button type="button" className="btn-secondary" onClick={() => window.location.assign('/dashboard')}>Go to the dashboard</button>
        </div>
      </div>
    )
  }
}
