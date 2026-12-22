// npm run build:internal 후 실행. 사내 계정과 API를 모의하고 그 밖의 모든 요청은 차단한다.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const site = 'http://localhost:5189'
const user = {name:'생산 담당자', usr:'worker', teams:['생산'], roles:[], can_approve:true, can_audit:false}
const version = id => String(id).repeat(64)
const todo = (id,extra={}) => ({ todo_id:'TODO-'+id, version:version(id), kind:'assigned',
  priority:'normal', due:null, from_team:null, ...extra })
const handoff = {
  team:'생산', number:'MFG-WO-2026-00031', kind:'handoff', from_team:'설계', title:'설계 변경 생산 적용',
  priority:'high', due:'2001-02-03', reason:'설계 변경 통지 배포', action:'작업지시의 적용 번호를 확인하세요.',
  todos:[todo(1,{kind:'handoff', priority:'high', due:'2001-02-03', from_team:'설계'}),todo(2)],
}
const assigned = {
  team:'생산', number:'MFG-WO-2026-00032', kind:'assigned', from_team:null, title:'조립 작업지시 확인',
  priority:'normal', due:null, reason:'내게 배정된 작업지시', action:'작업 대상 품번을 확인하세요.',
  todos:[todo(3)],
}
const pending = {
  team:'생산', number:'MFG-WO-2026-00033', kind:'pending', from_team:null, title:'작성 중인 작업지시',
  priority:'normal', due:null, reason:'임시 저장한 작업지시', action:'자재 명세서를 확인하세요.',
}
const section = (items, flags = {}) => ({items, more:false, limited:false, error:false, ...flags})
const requests = ['대기', '반영 확인 필요'].map((status, i) => ({
  id:71+i, run_id:'run-'+i, status, kind:'lot_block', target:'Batch/LOT-'+i, created_at:'2026-12-01T02:00:00Z',
  title:'LOT-'+i+' 사용 중지', summary:'품질 검사 검토', actions:[{type:'block_batch', label:'LOT 사용 중지'}],
  evidence:{document:{doc_no:'QC-'+i}, failed_checks:[]},
}))
let partial = false
let overlap = false
let extra = Array.from({length:5},(_,i)=>({...pending,team:'구매',number:'PO-'+i,title:'발주서',
  reason:'입고 미완료',action:'입고 수량을 확인하세요.',due:i===0 ? new Intl.DateTimeFormat('sv-SE').format(new Date()) : null}))
let assignments = [handoff,assigned]
const calls = []
const replies = []
const pages = []
const pageReplies = []
let reads = 0
let firstPageMore = false
let fullReads = 0
const nextAssigned = 'v1.assignments.all.12'
const nextPending = 'v1.pending.구매.3.1'
const browser = await chromium.launch({channel:'chrome'})
try {
  const p = await browser.newPage({viewport:{width:1280,height:860}, reducedMotion:'reduce', serviceWorkers:'block'})
  p.setDefaultTimeout(7000)
  const errors = []
  p.on('pageerror', e => errors.push(e.message))
  await p.route('**/*', route => {
    const req = route.request()
    const url = new URL(req.url())
    const key = req.method() + ' ' + url.pathname
    const send = json => route.fulfill({json})
    if (url.origin === site) {
      if (key === 'GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        const path = key === 'GET /' ? '/index.html' : url.pathname
        return route.fulfill({path:fileURLToPath(new URL((process.env.COPILOT_HOME_DIST || '../dist-internal')+path,import.meta.url))})
      }
      switch (key) {
        case 'GET /api/auth/mode': return send({environment:'production', mode:'erpnext'})
        case 'POST /api/auth/login': return send({token:'fixture', user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/agent/recent':
        case 'GET /api/batches': return send([])
        case 'GET /api/change-requests/summary': return send({pending:1, recovery:1, applied:0})
        case 'GET /api/change-requests': {
          const filter = url.searchParams.get('filter')
          return send(requests.filter(row => !filter || row.status === {pending:'대기', recovery:'반영 확인 필요'}[filter]))
        }
        case 'POST /api/home/assignments/complete':
        case 'POST /api/home/assignments/check': {
          if (req.headers().authorization !== 'Bearer fixture') errors.push('배정 처리 세션 누락')
          calls.push([url.pathname.split('/').pop(),req.postDataJSON()])
          const reply = replies.shift()
          if (!reply) { errors.push('확인 없는 배정 처리'); return route.abort() }
          return reply === 'abort' ? route.abort() : route.fulfill(reply)
        }
        case 'GET /api/home/inbox/page': {
          reads++
          if (req.headers().authorization !== 'Bearer fixture') errors.push('페이지 세션 누락')
          const params = Object.fromEntries(url.searchParams)
          pages.push(params)
          const fallback = section(params.section==='assignments' ? assignments :
            [overlap ? {...pending,number:handoff.number} : pending,...extra])
          const reply = pageReplies.shift() ?? fallback
          if (reply === 'abort') return route.abort()
          return send({scope:'personal',teams:user.teams,can_review:user.can_approve,
            section:params.section,team:params.team ?? null,...reply})
        }
        case 'GET /api/home/inbox':
          reads++
          fullReads++
          if (req.headers().authorization !== 'Bearer fixture') errors.push('사내 사용자 세션 누락')
          return send({scope:'personal', teams:user.teams, can_review:user.can_approve, sections:{
            assignments:partial ? section([handoff], {limited:true}) :
              section(assignments,firstPageMore ? {more:true,next:nextAssigned} : {}),
            pending:partial ? section([], {error:true}) : section([overlap ? {...pending,number:handoff.number} : pending,...extra],
              firstPageMore ? {more:true,next:'v1.pending.all.0.0.2.2.0.0.0.0'} : {}),
          }})
      }
    }
    errors.push(key)
    return route.abort()
  })

  const inbox = p.locator('.inbox')
  const rows = inbox.locator('.inbox-row')
  const row = item => rows.filter({hasText:item.number})
  const ready = () => p.locator('.inbox[aria-busy=false]').waitFor()
  const filter = async label => {
    await inbox.locator('.inbox-filters button').filter({hasText:label}).click()
    await ready()
  }
  const refresh = () => p.getByRole('button',{name:'새로고침',exact:true}).click()
  const widths = async () => {
    for (const width of [320,390,1280]) {
      await p.setViewportSize({width,height:860})
      assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width)
      const overflow = await p.locator('.inbox,.inbox-row,.inbox-filters,.inbox-lookup,.inbox-dialog,.inbox-pages').evaluateAll(nodes =>
        nodes.filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className))
      assert.deepEqual(overflow, [], '업무 목록 가로 넘침 ' + width)
    }
  }
  async function checkLinks(item) {
    const params = new URLSearchParams({task:item.team, record:item.number})
    for (const [link, page] of [['.inbox-flow','flow'],['.inbox-chat','chat']]) {
      assert.equal(await row(item).locator(link).getAttribute('href'), '#/'+page+'?'+params)
    }
  }

  await p.goto(site+'/#/home')
  await p.getByLabel('ERPNext 아이디').fill(user.usr)
  await p.getByLabel('비밀번호').fill('fixture')
  await p.getByRole('button',{name:'로그인'}).click()
  await inbox.locator('.inbox-more').waitFor()
  assert.equal(await rows.count(), 8)
  assert.equal(await inbox.locator('.inbox-brief').getAttribute('href'),'#/chat?example=briefing')
  if (process.env.COPILOT_HOME_SCREENSHOT) await p.screenshot({path:process.env.COPILOT_HOME_SCREENSHOT})
  await inbox.locator('.inbox-more').click()
  await rows.nth(9).waitFor()
  assert.equal(await rows.count(), 10)
  await widths()

  const query = inbox.getByLabel('내 업무 검색')
  const team = inbox.getByLabel('문서 부서')
  const due = inbox.getByLabel('기한과 긴급도')
  await team.selectOption('구매')
  assert.equal(await rows.count(),5)
  await due.selectOption('today')
  assert.equal(await rows.count(),1)
  await query.fill('po-0 입고')
  assert.equal(await rows.count(),1)
  await query.fill('없는 문서')
  await inbox.getByText(/조건과 일치하는 업무가 없습니다/).waitFor()
  await inbox.getByText('조건 지우기').click()
  await due.selectOption('late')
  assert.equal(await rows.count(),1)
  await row(handoff).waitFor()
  await due.selectOption('urgent')
  assert.equal(await rows.count(),1)
  await inbox.getByText('조건 지우기').click()
  await query.fill('todo-3')
  await row(assigned).waitFor()
  assert.equal(await rows.count(),1)
  await inbox.getByText('조건 지우기').click()
  await filter('배정 업무')
  assert.equal(await rows.count(), 2)
  const text = await row(handoff).innerText()
  assert.match(text, /설계 → 생산/)
  assert.match(text, /긴급/)
  assert.ok(text.includes(handoff.reason) && text.includes(handoff.action))
  await checkLinks(handoff)
  await checkLinks(assigned)
  await filter('미처리 문서')
  assert.equal(await rows.count(), 6)
  assert.equal(await inbox.locator('.inbox-complete').count(),0)
  await checkLinks(pending)
  await filter('변경 요청')
  assert.equal(await rows.count(), 2)
  const links = await rows.locator('.inbox-request').evaluateAll(nodes => nodes.map(n => n.getAttribute('href')).sort())
  assert.deepEqual(links, ['#/requests?id=71','#/requests?id=72'])
  assert.equal(await rows.locator('.inbox-chat,.inbox-flow').count(), 0)

  // 일부만 열람 가능한 배정 목록은 유지하고 실패한 미처리 목록의 이전 응답은 지운다.
  await filter('전체')
  partial = true
  await refresh()
  const notices = inbox.locator('.inbox-notice')
  await notices.filter({hasText:'조회 제한'}).first().waitFor()
  await notices.filter({hasText:'불러오지 못했습니다'}).first().waitFor()
  await row(handoff).waitFor()
  await rows.locator('.inbox-request').nth(1).waitFor()
  assert.equal(await rows.count(), 3)
  assert.equal(await row(assigned).count(), 0)
  assert.equal(await row(pending).count(), 0)
  await widths()

  partial = false
  extra = []
  await refresh()
  await row(pending).waitFor()
  await row(assigned).waitFor()
  assert.doesNotMatch(await inbox.innerText(), /조회 제한|불러오지 못했습니다/)
  overlap = true
  await refresh()
  await row(handoff).getByText(pending.action).waitFor()
  await rows.nth(3).waitFor()
  assert.equal(await rows.count(), 4)
  assert.equal(await row(handoff).count(), 1)
  assert.ok((await row(handoff).innerText()).includes(pending.action))
  await filter('미처리 문서')
  assert.equal(await rows.count(), 1)
  await checkLinks(handoff)
  assert.equal(await inbox.locator('.inbox-complete').count(),0)
  await filter('배정 업무')
  const modal = p.getByRole('dialog')
  const open = item => row(item).getByRole('button',{name:'배정 완료'}).click()
  const confirm = modal.getByRole('button',{name:'배정 1건 완료'})
  const check = modal.getByRole('button',{name:'ERP 상태 다시 확인'})
  const close = () => modal.getByRole('button',{name:'닫기'}).click()
  const target = (item,n) => ({team:item.team,number:item.number,todo_id:'TODO-'+n,version:version(n)})
  await open(handoff)
  await widths()
  assert.ok(await confirm.isDisabled())
  assert.match(await modal.innerText(),/승인·제출 상태는 유지/)
  assert.ok(!(await modal.innerText()).includes(version(1)))
  await modal.getByText('취소').click()
  assert.equal(calls.length,0)

  // 한 문서에 묶인 두 배정에서 선택한 한 건만 처리하고 최신 목록을 확인한다.
  await open(handoff)
  await modal.getByRole('radio').nth(1).click()
  const before = reads
  assignments = [{...handoff,todos:[todo(1)]},assigned]
  replies.push({json:{status:'completed',message:'ERP에서 배정 완료를 확인했습니다.'}})
  await confirm.click()
  await modal.getByText('ERP에서 배정 완료를 확인했습니다.').waitFor()
  await close()
  await row(handoff).waitFor()
  assert.ok(reads > before)
  assert.deepEqual(calls,[['complete',{...target(handoff,2),confirmed:true}]])

  // 연결이 끊긴 뒤 닫아도 확인 경로가 남고, 상태 확인은 쓰기를 반복하지 않는다.
  await open(assigned)
  replies.push('abort')
  await confirm.click()
  await check.waitFor()
  await close()
  assert.equal(await row(assigned).locator('.inbox-complete').count(),0)
  await inbox.getByRole('button',{name:'배정 상태 조회'}).click()
  replies.push({json:{status:'open',message:'ERP에서 열린 배정을 확인했습니다.'}})
  await check.click()
  await modal.getByText('아직 열려 있는 배정').waitFor()
  await modal.getByText('최신 목록 보기').click()
  await row(assigned).waitFor()
  assert.deepEqual(calls.slice(1),[['complete',{...target(assigned,3),confirmed:true}],['check',target(assigned,3)]])

  await open(assigned)
  assignments = [handoff]
  replies.push({status:409,json:{detail:'stale'}})
  await confirm.click()
  await modal.getByText(/담당자나 업무 상태가 변경/).waitFor()
  assert.equal(await confirm.count(),0)
  await modal.getByText('최신 목록 보기').click()
  await row(handoff).waitFor()
  assert.equal(await row(assigned).count(),0)

  await open(handoff)
  await modal.getByRole('radio').first().click()
  replies.push({status:503,json:{detail:'audit'}},{json:{status:'already_closed',message:'이미 완료된 상태입니다.'}})
  await confirm.click()
  await modal.getByText(/감사 기록 저장/).waitFor()
  assignments = []
  await check.click()
  await modal.getByText('이미 완료된 배정').waitFor()
  await close()
  assert.deepEqual(calls.slice(-2),[['complete',{...target(handoff,1),confirmed:true}],['check',target(handoff,1)]])
  assert.equal(calls.length,6)
  await inbox.getByText('현재 처리할 업무가 없습니다.').waitFor()
  await filter('전체')
  await row(handoff).waitFor()
  assert.equal(await inbox.locator('.inbox-complete').count(),0)
  // 버전이 누락된 배정에는 완료 기능을 보여 주지 않고, ERP 쓰기 권한 거절은 별도로 안내한다.
  assignments = [assigned,{...handoff,todos:[todo(1,{version:''})]}]
  await refresh()
  await row(assigned).waitFor()
  assert.equal(await row(handoff).locator('.inbox-complete').count(),0)
  await open(assigned)
  replies.push({status:403,json:{detail:'forbidden'}})
  await confirm.click()
  await modal.getByText(/배정 완료 권한이 없습니다/).waitFor()
  assert.equal(await check.count(),0)
  await modal.getByText('최신 목록 보기').click()
  await row(assigned).waitFor()
  await open(assigned)
  replies.push({json:{status:'open',message:'상태를 다시 확인하세요.'}},
    {json:{status:'unverified',message:'결과를 확인하지 못했습니다.'}},
    {status:404,json:{detail:'gone'}})
  await confirm.click()
  await check.click()
  await modal.getByText(/결과를 확인하지 못했습니다/).waitFor()
  assignments = []
  await check.click()
  await modal.getByText('배정 확인 불가').waitFor()
  assert.ok(!(await modal.innerText()).includes(assigned.number))
  await modal.getByText('최신 목록 보기').click()
  assert.deepEqual(calls.slice(-3).map(([operation])=>operation),['complete','check','check'])
  assert.equal(calls.length,10)
  // 첫 페이지 요약에서 다음 영역을 열어도 다른 영역이나 이전 사용자의 문서를 섞지 않는다.
  firstPageMore = true
  overlap = false
  assignments = [handoff]
  await refresh()
  await inbox.getByRole('button',{name:/배정 업무 다음 페이지/}).waitFor()
  const baseline = fullReads
  const next = inbox.getByRole('button',{name:'다음 페이지',exact:true})
  const previous = inbox.getByRole('button',{name:'이전 페이지',exact:true})
  const retry = inbox.getByRole('button',{name:'이 페이지 다시 조회'})
  const third = 'v1.assignments.all.24'
  const second = {...assigned,number:'WO-PAGE-2',todos:[todo(4)]}
  pageReplies.push(section([],{limited:true,more:true,next:third}))
  await inbox.getByRole('button',{name:/배정 업무 다음 페이지/}).click()
  await ready()
  assert.deepEqual(pages.at(-1),{section:'assignments',cursor:nextAssigned})
  assert.equal(await rows.count(),0)
  assert.ok(await next.isEnabled())
  await inbox.getByText(/조회 제한/).waitFor()
  await widths()
  pageReplies.push(section([assigned],{scope:'shared'}))
  await next.click()
  await retry.waitFor()
  assert.deepEqual(pages.at(-1),{section:'assignments',cursor:third})
  assert.equal(await rows.count(),0)
  assert.equal(await inbox.locator('.inbox-complete').count(),0)
  pageReplies.push(section([assigned]))
  await retry.click()
  await row(assigned).waitFor()
  assert.deepEqual(pages.at(-1),{section:'assignments',cursor:third})
  assert.ok(await next.isDisabled())
  await query.fill('WO-PAGE-2')
  assert.equal(await rows.count(),0)
  pageReplies.push(section([second],{more:true,next:third}))
  await previous.click()
  await row(second).waitFor()
  assert.deepEqual(pages.at(-1),{section:'assignments',cursor:nextAssigned})
  assert.equal(await query.inputValue(),second.number)
  const beforeFilter = reads
  await team.selectOption('생산')
  await due.selectOption('none')
  assert.equal(reads,beforeFilter)
  await open(second)
  replies.push({json:{status:'completed',message:'ERP에서 완료를 확인했습니다.'}})
  pageReplies.push(section([]))
  await confirm.click()
  await modal.getByText('배정 완료 확인').waitFor()
  await close()
  await ready()
  assert.equal(await rows.count(),0)
  assert.deepEqual(calls.at(-1),['complete',{...target(second,4),confirmed:true}])
  assert.deepEqual(pages.at(-1),{section:'assignments',cursor:nextAssigned})
  await inbox.getByText('조건 지우기').click()
  pageReplies.push(section([assigned],{more:true,next:nextAssigned}))
  await previous.click()
  await row(assigned).waitFor()
  assert.deepEqual(pages.at(-1),{section:'assignments'})
  assert.equal(await row(handoff).count(),0)
  assert.ok(await previous.isDisabled())
  // 미처리 부서는 첫 위치부터 서버에서 다시 조회하고 해당 부서의 페이지 위치만 전달한다.
  await filter('미처리 문서')
  const order = {...pending,team:'구매',number:'PO-PAGE-1',title:'발주서'}
  pageReplies.push(section([order],{more:true,next:nextPending}))
  await team.selectOption('구매')
  await row(order).waitFor()
  assert.deepEqual(pages.at(-1),{section:'pending',team:'구매'})
  pageReplies.push('abort')
  await next.click()
  await retry.waitFor()
  assert.deepEqual(pages.at(-1),{section:'pending',team:'구매',cursor:nextPending})
  assert.equal(await rows.count(),0)
  assert.doesNotMatch(await inbox.locator('.inbox-pages').innerText(),/확인한 문서/)
  pageReplies.push(section([{...order,number:'PO-PAGE-2'}]))
  await retry.click()
  await rows.filter({hasText:'PO-PAGE-2'}).waitFor()
  if (process.env.COPILOT_PAGE_SCREENSHOT) await p.screenshot({path:process.env.COPILOT_PAGE_SCREENSHOT})
  await widths()
  pageReplies.push(section([pending]))
  await team.selectOption('생산')
  await row(pending).waitFor()
  assert.deepEqual(pages.at(-1),{section:'pending',team:'생산'})
  assert.ok(await previous.isDisabled())
  assert.equal(fullReads,baseline)
  await filter('전체')
  assert.equal(fullReads,baseline+1)
  await team.selectOption('구매')
  pageReplies.push(section([pending]))
  await inbox.getByRole('button',{name:/구매 미처리 문서 보기/}).click()
  await retry.waitFor()
  assert.deepEqual(pages.at(-1),{section:'pending',team:'구매'})
  assert.equal(await rows.count(),0)
  pageReplies.push(section([order]))
  await retry.click()
  await row(order).waitFor()
  assert.equal(await team.inputValue(),'구매')
  assert.equal(pageReplies.length,0)
  assert.equal(calls.length,11)
  assert.deepEqual(errors, [])
  console.log('사내 홈 8건, 배정·미처리 페이지 이동과 권한 재조회, 검색·부서·기한 필터, 단건 완료와 오류 복구, 모바일 확인')
} finally {
  await browser.close()
}
