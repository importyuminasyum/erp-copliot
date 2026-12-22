// 사내 빌드의 개인 업무 브리핑만 확인한다. 로컬 파일과 모의 응답 이외에는 접근하지 않는다.
import assert from 'node:assert/strict'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const build = process.argv[2] || fileURLToPath(new URL('../dist-internal', import.meta.url))
const site = 'http://localhost:5189'
const ref = {team:'생산', number:'MFG-WO-2026-00003'}
const user = {name:'생산 담당자', usr:'worker', teams:['생산'], roles:[], can_approve:false, can_audit:false}
const empty = {items:[], limited:false, more:false, error:false}
const browser = await chromium.launch({channel:'chrome'})
try {
  const p = await browser.newPage({viewport:{width:1280,height:860}, serviceWorkers:'block'})
  p.setDefaultTimeout(7000)
  const errors = [], calls = []
  p.on('pageerror', e => errors.push(e.message))
  await p.route('**/*', route => {
    const req = route.request(), url = new URL(req.url())
    const key = req.method() + ' ' + url.pathname
    const send = json => route.fulfill({json})
    if (url.origin === site) {
      if (key === 'GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        return route.fulfill({path:resolve(build, key === 'GET /' ? 'index.html' : url.pathname.slice(1))})
      }
      switch (key) {
        case 'GET /api/auth/mode': return send({environment:'production', mode:'erpnext'})
        case 'POST /api/auth/login': return send({token:'fixture', user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/agent/recent':
        case 'GET /api/change-requests':
        case 'GET /api/batches': return send([])
        case 'GET /api/change-requests/summary': return send({pending:0, recovery:0, applied:0})
        case 'GET /api/home/inbox':
          return send({scope:'personal', teams:user.teams, can_review:false, sections:{assignments:empty, pending:empty}})
        case 'GET /api/workcases/documents':
          return send({numbers:[ref.number], more:false, page_size:40, limited:false})
        case 'GET /api/workcases/flow':
          return send({...ref, steps:[{kind:'work_order', label:'작업지시', number:ref.number, state:'confirmed',
            facts:['제조 전표 확인'], via:'', action:''}]})
        case 'POST /api/agent/chat': {
          const body = req.postDataJSON()
          if (req.headers().authorization !== 'Bearer fixture') errors.push('사내 사용자 세션 누락')
          calls.push(body)
          const result = body.mode === 'general' ? {text:'일반 답변'} : {
            source:'내 ERP 업무', text:ref.number+' · 제조 전표를 확인하세요.', page:'home', inbox_refs:[ref],
          }
          return route.fulfill({contentType:'application/x-ndjson', body:JSON.stringify(result)+'\n{"done":true}\n'})
        }
      }
    }
    errors.push(key)
    return route.abort()
  })
  const button = name => p.getByRole('button',{name,exact:true})
  const message = p.getByLabel('메시지',{exact:true})
  await p.goto(site+'/#/home?lot=TEST-42')
  await p.getByLabel('ERPNext 아이디').fill(user.usr)
  await p.getByLabel('비밀번호').fill('fixture')
  await button('로그인').click()
  await p.locator('.inbox-brief').click()
  assert.equal(await message.inputValue(), '오늘 내가 할 일 알려줘')
  assert.deepEqual(calls, [])
  const prompt = p.locator('.chat-prompts')
  for (const label of ['오늘 할 일','인계 업무','기한 지남','미처리 문서']) {
    await prompt.getByText(label, {exact:false}).first().waitFor()
  }
  await button('보내기').click()
  const links = p.locator('.chat-inbox-links')
  await links.first().waitFor()
  assert.deepEqual(calls[0], {question:'오늘 내가 할 일 알려줘', mode:'auto', history:[]})
  const path = '#/flow?' + new URLSearchParams({task:ref.team, record:ref.number})
  assert.equal(await links.locator('a').first().getAttribute('href'), path)
  for (const width of [320,390,1280]) {
    await p.setViewportSize({width, height:820})
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width)
  }
  await p.locator('.follow-ups button').filter({hasText:'기한 지남'}).click()
  await links.nth(1).waitFor()
  assert.match(calls[1].question, /기한이 지난 업무/)
  await button('일반 대화').click()
  await message.fill('안녕')
  await button('보내기').click()
  await p.getByText('일반 답변',{exact:true}).waitFor()
  assert.deepEqual(calls[2], {mode:'general', question:'안녕', history:[]})
  await links.first().locator('a').first().click()
  await p.locator('.wc-title').getByText(ref.number).waitFor()
  assert.equal(p.url().split('#')[1], path.slice(1))
  assert.deepEqual(errors, [])
  console.log('홈 → 업무 질문 초안, 추천 질문, 일반 대화 기록 분리, 문서 근거 링크와 모바일 너비 확인')
} finally {
  await browser.close()
}
