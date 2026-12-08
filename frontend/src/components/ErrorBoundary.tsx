import { Component, type ErrorInfo, type ReactNode } from 'react'

/**
 * Error boundary. A crashed panel shows what failed and where, and the rest of
 * the demo keeps working -- a judge should never see a white screen, and a
 * silent catch would be worse than a visible one.
 */
export class ErrorBoundary extends Component<
  { children: ReactNode; label: string },
  { error: Error | null; info: string }
> {
  state = { error: null as Error | null, info: '' }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    this.setState({ info: info.componentStack ?? '' })
    // eslint-disable-next-line no-console -- a visible record is wanted here
    console.error(`[LakeWatch] panel "${this.props.label}" failed:`, error)
  }

  render() {
    if (this.state.error) {
      return (
        <div className="panel border-caution-400/40 p-5" role="alert" data-errorboundary={this.props.label}>
          <div className="label-instrument text-caution-300">
            Panel failed &middot; {this.props.label}
          </div>
          <p className="mt-2 text-sm text-ink-100">{this.state.error.message}</p>
          <details className="mt-3">
            <summary className="label-instrument cursor-pointer">component stack</summary>
            <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap text-2xs text-ink-300">
              {this.state.info}
            </pre>
          </details>
        </div>
      )
    }
    return this.props.children
  }
}
