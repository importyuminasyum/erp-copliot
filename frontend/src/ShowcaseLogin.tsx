import { useRef, useState, type ComponentProps, type ReactNode } from 'react'
import { loginShowcase } from './api'
import profiles from '../showcase-profiles.json'
import Icon from './Icon'
import './showcase.css'

export default function ShowcaseLogin({children, manualBusy, onReady}:{children:ReactNode; manualBusy:boolean; onReady:()=>void}) {
  const [pending,setPending] = useState('')
  const [error,setError] = useState('')
  const lock=useRef(false)
  async function enter(key: string) {
    if (lock.current || manualBusy) return
    lock.current=true
    setPending(key)
    setError('')
    try {
      await loginShowcase(key)
      window.history.replaceState(null,'',location.pathname+'#/home')
      onReady()
    } catch (e) {
      setError(e instanceof Error && e.name !== 'TypeError' ? e.message : '시연 서버와 연결할 수 없습니다. 다시 시도하세요.')
      setPending('')
      lock.current=false
    }
  }
  return <main className="showcase-gate">
    <section aria-labelledby="showcase-heading">
      <header>
        <div className="showcase-brand"><span><Icon name="bom" size={22}/></span>ERP Copilot</div>
        <span>시연 전용</span>
      </header>
      <h1 id="showcase-heading">어느 부서의 업무를 볼까요?</h1>
      <p>계정을 선택하면 해당 직원의 업무 홈으로 바로 이동합니다.</p>
      <div className="showcase-roles" aria-busy={!!pending}>
        {profiles.map(group=><div className="showcase-group" key={group.team}>
          <h2><Icon name={group.icon as ComponentProps<typeof Icon>['name']} size={20}/>{group.team}</h2>
          <div>{group.roles.map(role=><button type="button" key={role.key}
            disabled={!!pending || manualBusy} aria-label={role.name} onClick={()=>enter(role.key)}>
            <span>{role.name}<small>{pending===role.key ? 'ERP 계정 확인 중…' : role.detail}</small></span>
            <Icon name="arrow" size={17}/>
          </button>)}</div>
        </div>)}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="showcase-foot">
        <span>계정 변경은 업무 홈에서 로그아웃 후 가능합니다.</span>
        <details onToggle={()=>setError('')}>
          <summary>아이디로 로그인</summary>
          <fieldset disabled={!!pending}>{children}</fieldset>
        </details>
      </div>
    </section>
  </main>
}
