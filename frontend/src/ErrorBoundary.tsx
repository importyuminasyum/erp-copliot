import { Component, type ReactNode } from 'react'

/** 화면 하나가 깨져도 앱 전체가 하얗게 되지 않게: 메시지와 다시 시도 버튼을 보여 준다. */
export default class ErrorBoundary extends Component<{ children: ReactNode; resetKey: string }, { error: Error | null }> {
  state = { error: null as Error | null }
  static getDerivedStateFromError(error: Error) { return { error } }
  componentDidUpdate(prev: { resetKey: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null })
  }
  render() {
    if (!this.state.error) return this.props.children
    return (
      <section className="view">
        <div className="panel error">
          <h3>이 화면을 그리다 오류가 났어요</h3>
          <p className="mono small">{this.state.error.message}</p>
          <button onClick={() => this.setState({ error: null })}>다시 시도</button>
        </div>
      </section>
    )
  }
}
