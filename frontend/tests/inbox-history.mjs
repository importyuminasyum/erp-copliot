// 사내 빌드와 모의 사용자 한 명만 사용한다. 실제 ERP와 외부 서버에는 연결하지 않는다.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const dist = process.env.COPILOT_HOME_DIST || '../dist-internal'
const origin = 'http://localhost:5189'
const user = {usr:'fixture',name:'생산 직원',teams:['생산'],roles:[],can_approve:false,can_audit:false}
const empty = {items:[],limited:false,error:false,more:false}
const completed = {team:'생산',number:'WO-2026-0123',title:'작업 지시서',todo_id:'TODO-1',
  method:'completed',confirmed_at:'2026-12-17T16:03:00+00:00'}
const checked = {...completed,todo_id:'TODO-2',method:'rechecked',confirmed_at:'2026-12-18T02:04:00Z'}
const result = (items,flags={})=>({json:{...empty,days:30,limit:10,items,...flags}})
const full = result([checked,completed])
let answer = full
let calls = 0
const errors = []
const browser = await chromium.launch({channel:'chrome'})
try {
  const p = await browser.newPage({viewport:{width:1280,height:840},serviceWorkers:'block',timezoneId:'Asia/Seoul'})
  p.setDefaultTimeout(7000)
  p.on('pageerror',e=>errors.push(e.message))
  await p.route('**/*',route=>{
    const req = route.request()
    const url = new URL(req.url())
    const key = req.method()+' '+url.pathname
    const send = json=>route.fulfill({json})
    if (url.origin===origin) {
      if (key==='GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        return route.fulfill({path:fileURLToPath(new URL(dist+(key==='GET /'?'/index.html':url.pathname),import.meta.url))})
      }
      switch (key) {
        case 'GET /api/auth/mode': return send({environment:'production',mode:'erpnext'})
        case 'POST /api/auth/login': return send({token:'fixture',user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/agent/recent':
        case 'GET /api/change-requests':
        case 'GET /api/batches': return send([])
        case 'GET /api/change-requests/summary': return send({pending:0,recovery:0,applied:0})
        case 'GET /api/home/inbox': return send({scope:'personal',teams:user.teams,can_review:false,
          sections:{assignments:empty,pending:empty}})
        case 'GET /api/home/inbox/page': return send({...empty,scope:'personal',teams:user.teams,can_review:false,
          section:'assignments',team:null,next:null})
        case 'GET /api/home/assignments/history':
          calls++
          if (req.headers().authorization!=='Bearer fixture' || url.search) errors.push('본인 계정 범위 확인 필요')
          return answer==='abort' ? route.abort() : route.fulfill(answer)
      }
    }
    errors.push(key)
    return route.abort()
  })
  await p.goto(origin+'/#/home')
  await p.getByLabel('ERPNext 아이디').fill('fixture')
  await p.getByLabel('비밀번호').fill('fixture')
  await p.getByRole('button',{name:'로그인'}).click()
  const inbox = p.locator('.inbox')
  const ready = () => p.locator('.inbox[aria-busy=false]').waitFor()
  const filters = inbox.locator('.inbox-filters')
  const open = () => inbox.getByRole('button',{name:'내 완료 내역',exact:true}).click()
  const dialog = p.getByRole('dialog',{name:'내 완료 내역'})
  const entries = dialog.getByRole('listitem')
  const close = () => dialog.getByRole('button',{name:'닫기'}).click()
  const reload = () => dialog.getByRole('button',{name:'다시 조회'}).click()
  await ready()
  const initial = await filters.innerText()
  assert.equal(calls,0)
  await open()
  await entries.nth(1).waitFor()
  assert.equal(calls,1)
  assert.match(await dialog.innerText(),/최근 30일.*최대 10건/)
  assert.match(await entries.first().innerText(),/다시 조회해 완료 확인/)
  assert.match(await entries.last().innerText(),/완료 요청 후 확인/)
  assert.match(await entries.last().innerText(),/확인 시각 2026-12-18 01:03/)
  assert.match(await entries.first().innerText(),/TODO-2/)
  assert.match(await entries.last().innerText(),/TODO-1/)
  assert.equal(await dialog.getByRole('link').first().getAttribute('href'),
    '#/flow?'+new URLSearchParams({task:'생산',record:completed.number}))
  assert.deepEqual((await dialog.getByRole('button').allTextContents()).sort(),['닫기','다시 조회'].sort())
  if (process.env.COPILOT_HISTORY_SCREENSHOT) await p.screenshot({path:process.env.COPILOT_HISTORY_SCREENSHOT})
  for (const width of [320,390,820,1280]) {
    await p.setViewportSize({width,height:840})
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),width)
    assert.deepEqual(await p.locator('.inbox,.inbox-shortcuts,.inbox-history,.inbox-history li').evaluateAll(nodes=>
      nodes.filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.className)),[],'완료 내역 화면 가로 넘침 '+width)
  }
  await close()
  await dialog.waitFor({state:'hidden'})
  assert.equal(await filters.innerText(),initial)
  await filters.getByRole('button',{name:/배정 업무/}).click()
  await ready()
  assert.equal(calls,1)

  answer = result([])
  await open()
  await dialog.getByText(/확인된 완료 내역이 없습니다/).waitFor()
  assert.equal(calls,2)
  assert.equal(await entries.count(),0)
  answer = result([checked],{limited:true,more:true,error:true})
  await reload()
  await dialog.getByRole('alert').waitFor()
  assert.match(await dialog.innerText(),/조회 제한/)
  assert.match(await dialog.innerText(),/조회 한도/)
  assert.equal(await entries.count(),1)
  assert.doesNotMatch(await dialog.innerText(),/TODO-1|내역이 없습니다/)
  answer = {status:403,json:{detail:'거절'}}
  await reload()
  await dialog.getByText(/현재 계정으로 완료 내역/).waitFor()
  assert.equal(await entries.count(),0)
  answer = 'abort'
  await reload()
  await dialog.getByText(/불러오지 못했습니다/).waitFor()
  assert.doesNotMatch(await dialog.innerText(),/내역이 없습니다/)
  answer = full
  await reload()
  await entries.nth(1).waitFor()
  assert.equal(calls,6)
  await p.keyboard.press('Escape')
  await dialog.waitFor({state:'hidden'})
  assert.deepEqual(errors,[])
  console.log('개인 완료 내역 수동 조회, 처리 근거·시각·문서 연결, 제한과 오류 복구, 기존 건수 및 모바일 확인')
} finally {
  await browser.close()
}
