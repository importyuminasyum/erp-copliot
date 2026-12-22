// 사내 빌드와 모의 감사 API로만 검사한다. 배정 처리 및 ERP 호출은 허용하지 않는다.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const dist = process.env.COPILOT_AUDIT_DIST || '../dist-internal'
const site = 'http://localhost:5189'
const user = {name:'감사 담당',usr:'auditor',teams:['관리'],roles:[],can_audit:true,can_approve:false}
const doc = {team:'생산',number:'WO-17',version:'a'.repeat(64)}
const source = 'af1234567890'
const log = (id,action,target,detail) => ({
  id,action,target,detail,actor:'테스트 담당자',at:'2026-12-20T06:30:00Z',
})
const request = [
  log(11,'ERP 부분 반영','Batch/R-23',{change_request_id:123,results:[{ok:false,action:'이력 기록',detail:'기록 미확인'}]}),
  log(10,'변경 요청 승인','Batch/R-23',{change_request_id:123,review_version:2}),
  log(1,'원본 등록',source,{}),
]
const all = [
  ...request.slice(0,2),
  log(12,'변경 요청 결재 차단','Batch/R-41',{change_request_id:124,operation:'승인',reason:'등록자와 승인자 동일'}),
  log(9,'배정 업무 완료 결과','TODO-100',{...doc,status:'completed',after:'Closed',erp_response:true}),
  log(8,'배정 업무 재확인 실패','내 배정 업무',{status:'unavailable',reason:'ERP 조회 오류'}),
  log(7,'배정 업무 완료 차단','내 배정 업무',{status:'denied',reason:'배정 또는 문서 조회 불가'}),
  log(6,'배정 업무 재확인','TODO-10',{...doc,status:'already_closed',after:'Closed'}),
  log(5,'배정 업무 완료 결과','TODO-10',{...doc,status:'unverified',reason:'완료 후 상태 조회 불가',erp_response:false}),
  log(4,'배정 업무 완료 요청','TODO-10',{...doc,status:'requested',before:'Open',confirmed:true}),
  log(3,'배정 업무 완료 차단','TODO-9',{...doc,status:'changed',reason:'배정 정보 변경'}),
  log(2,'구매 문서 대조','발주서/PO-1',{status:'일치',counts:{일치:3}}),
  request[2],
]
const browser = await chromium.launch({channel:'chrome'})
try {
  const p = await browser.newPage({viewport:{width:1280,height:820},serviceWorkers:'block'})
  p.setDefaultTimeout(7000)
  const errors = []
  let fails = false
  p.on('pageerror',err=>errors.push(err.message))
  await p.route('**/*',route=>{
    const req = route.request()
    const url = new URL(req.url())
    const key = req.method()+' '+url.pathname
    const send = json=>route.fulfill({json})
    if (url.origin === site) {
      if (key === 'GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        return route.fulfill({path:fileURLToPath(new URL(dist+(key==='GET /'?'/index.html':url.pathname),import.meta.url))})
      }
      switch (key) {
        case 'GET /api/auth/mode': return send({environment:'production',mode:'erpnext'})
        case 'POST /api/auth/login': return send({token:'fixture',user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/change-requests/summary': return send({pending:0,recovery:0,applied:1})
        case 'GET /api/audit-logs':
          if (req.headers().authorization!=='Bearer fixture') errors.push('세션 누락')
          if (fails) return route.fulfill({status:403,json:{detail:'감사 기록 관리자만 열람할 수 있습니다.'}})
          return send(url.searchParams.get('request_id')==='123'?request:all)
      }
    }
    errors.push(key)
    return route.abort()
  })
  const widths = async () => {
    for (const width of [320,390,1024,1280]) {
      await p.setViewportSize({width,height:820})
      assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),width)
      const overflow = await p.locator('.audit-view,.audit-controls,.audit-trail,.audit-line,.audit-info').evaluateAll(nodes=>
        nodes.filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.className))
      assert.deepEqual(overflow,[],'감사 화면 가로 넘침 '+width)
    }
  }
  await p.goto(site+'/#/audit')
  await p.getByLabel('ERPNext 아이디').fill('auditor')
  await p.getByLabel('비밀번호').fill('fixture')
  await p.getByRole('button',{name:'로그인'}).click()
  const rows = p.locator('.audit-line')
  const at = id=>rows.filter({has:p.getByText('기록 '+id,{exact:true})})
  const choice = label=>p.locator('.audit-groups').getByRole('button',{name:new RegExp('^'+label)}).click()
  const search = p.getByLabel('감사 기록 검색')
  const review = p.getByLabel('미확인·재확인 기록')
  const ledger = p.locator('.audit-ledger')
  await rows.nth(10).waitFor()
  assert.doesNotMatch(await ledger.innerText(),/already_closed|unverified|erp_response|confirmed|status|team|true|false|Open|Closed|aaaaaaa|af1234567890/)
  assert.match(await at(9).innerText(),/완료 확인/)
  assert.match(await at(9).innerText(),/ERP 성공 응답 수신/)
  assert.match(await at(4).innerText(),/처리 전 미완료/)
  assert.match(await at(4).innerText(),/사용자 완료 확인 예/)
  assert.match(await at(5).innerText(),/ERP 성공 응답 미확인/)
  assert.match(await at(6).innerText(),/처리 후 완료/)
  assert.match(await at(3).innerText(),/배정 변경/)
  await at(4).getByText('식별자 확인').click()
  assert.ok((await at(4).innerText()).includes(doc.version))
  await widths()
  await choice('배정 업무')
  assert.equal(await rows.count(),7)
  assert.equal(await rows.filter({hasText:'내 배정 업무'}).getByRole('button').count(),0)
  await review.check()
  assert.equal(await rows.count(),5)
  await search.fill('결과 미확인')
  assert.equal(await rows.count(),1)
  await at(5).getByRole('button',{name:/배정 이력 3건/}).click()
  assert.equal(await rows.count(),3)
  assert.match(await rows.first().innerText(),/완료 요청/)
  assert.match(await rows.last().innerText(),/이미 완료됨/)
  assert.doesNotMatch(await ledger.innerText(),/TODO-100/)
  const trail = p.getByRole('list',{name:'배정 처리 순서'})
  assert.match(await trail.innerText(),/완료 요청 접수[\s\S]*결과 미확인[\s\S]*재확인 · 이미 완료됨/)
  if (process.env.COPILOT_AUDIT_SCREENSHOT) await p.screenshot({path:process.env.COPILOT_AUDIT_SCREENSHOT})
  await widths()
  await p.getByText('목록으로 돌아가기').click()
  assert.equal(await search.inputValue(),'결과 미확인')
  assert.equal(await rows.count(),1)
  await p.getByText('조건 지우기').click()
  await choice('문서')
  assert.equal(await rows.count(),2)
  await search.fill(source)
  assert.equal(await rows.count(),1)
  await at(1).getByText('식별자 확인').click()
  assert.ok((await at(1).innerText()).includes(source))
  await p.getByText('조건 지우기').click()
  await choice('변경 요청')
  assert.equal(await rows.count(),3)
  assert.match(await at(12).innerText(),/요청 작업 승인/)
  assert.doesNotMatch(await at(12).innerText(),/operation/)
  await review.check()
  assert.equal(await rows.count(),1)
  assert.match(await rows.first().innerText(),/기록 미확인/)
  await search.fill('#123')
  await p.getByText('요청 #123 이력 보기').click()
  await p.locator('.audit-context').waitFor()
  assert.equal(await rows.count(),3)
  assert.match(await rows.first().innerText(),/원본 등록/)
  assert.doesNotMatch(await ledger.innerText(),/TODO-/)
  await p.getByText('전체 기록',{exact:true}).click()
  await rows.nth(10).waitFor()
  fails=true
  await p.getByRole('button',{name:'새로고침',exact:true}).click()
  await p.getByRole('alert').filter({hasText:'감사 기록 관리자'}).waitFor()
  assert.equal(await rows.count(),0)
  assert.deepEqual(errors,[])
  console.log('배정·변경 요청·문서 필터, 상태 번역, 식별자 접기, 동일 배정 이력과 검색 복원, 권한 재확인 및 모바일 통과')
} finally {
  await browser.close()
}
