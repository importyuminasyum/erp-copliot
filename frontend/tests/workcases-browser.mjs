// 임시 Vite와 모의 응답만 사용한다. 알 수 없는 API 및 외부 요청은 전부 차단한다.
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { createServer } from 'vite'

const teams = {
  설계: ['JM-3', 'item', '품번', 'drawing', '도면'],
  생산: ['MFG-WO-2026-00003', 'work_order', '작업 지시', 'production', '생산 실적'],
  구매: ['PUR-ORD-2026-00004', 'purchase_order', '발주서', 'receipt', '입고 전표'],
  품질: ['QC-2026-00005', 'incoming_inspection', '검사 기록', 'lot', '자재 LOT'],
  영업: ['MAT-DN-2026-00006', 'delivery', '출하 전표', 'sales_order', '수주'],
}
const numbers = team => [teams[team][0], teams[team][0] + '-수정본']
const flow = (team, number) => {
  const [, kind, label, next, title] = teams[team]
  return {team, number, progress:{scope:'personal',today:'2026-12-22',tasks:[
    {kind,number,handoff:true,to_team:team,due:'2026-12-19'},
  ]}, steps: [
    {kind, label, number, state:'confirmed', facts:[team + ' 문서 ' + number], via:'', action:''},
    {kind:next, label:title, number:'REF-' + number, state:'attention', facts:[number + ' 연결 기록'],
      via:'원본 번호', action:title + ' 확인 필요'},
    {kind:'design_change', label:'관련 변경 통지', number:null, state:'limited', facts:[],
      via:'품번', action:'열람 범위 확인'},
  ]}
}
const direct = '연결된 문서 번호와 근거를 알려줘'
const questions = []
const errors = []
const empty = {items:[], more:false, limited:false, error:false}
let deny = ''
process.env.VITE_API_URL = '/fixture'
const server = await createServer({mode:'development', server:{host:'127.0.0.1', port:0}})
let browser
try {
  await server.listen()
  const base = 'http://127.0.0.1:' + server.httpServer.address().port
  browser = await chromium.launch({channel:'chrome'})
  const p = await browser.newPage({viewport:{width:1366, height:860}, serviceWorkers:'block'})
  p.setDefaultTimeout(7000)
  p.on('pageerror', error => errors.push(error.message))
  await p.route('**/*', route => {
    const req = route.request()
    const {origin, pathname, searchParams} = new URL(req.url())
    const send = (json, status = 200) => route.fulfill({json, status})
    if (origin === base && req.method() === 'GET') {
      if (!pathname.startsWith('/fixture/') && !['fetch','xhr'].includes(req.resourceType())) return route.continue()
      const team = searchParams.get('team')
      const number = searchParams.get('number')
      switch (pathname) {
        case '/fixture/auth/mode': return send({mode:'off', roles:[], environment:'demo'})
        case '/fixture/agent/status': return send({})
        case '/fixture/home/inbox': return send({scope:'shared', sections:{assignments:empty, pending:empty}})
        case '/fixture/change-requests/summary': return send({pending:0, recovery:0, applied:0})
        case '/fixture/eval/validation': return send({groups:[{llm:1,total:1}]})
        case '/fixture/batches/R-2411-07': return send({batch_no:'R-2411-07', item_code:'RD-80', qty:54, disabled:false})
        case '/fixture/batches':
        case '/fixture/change-requests':
        case '/fixture/audit-logs': return send([])
        case '/fixture/workcases/documents': {
          if (deny === 'documents') return send({},403)
          if (!teams[team]) return send({},422)
          const query = searchParams.get('q') ?? ''
          const limited = deny === 'partial'
          const visible = limited ? numbers(team).slice(0,1) : numbers(team)
          return send({numbers:visible.filter(n => n.includes(query)), more:false, page_size:40, limited})
        }
        case '/fixture/workcases/flow':
          if (deny === 'flow') return send({},403)
          if (!teams[team] || !numbers(team).includes(number)) return send({},404)
          return send(flow(team,number))
      }
    }
    if (origin === base && req.method() === 'POST' && pathname === '/fixture/agent/chat') {
      const body = req.postDataJSON()
      questions.push(body)
      const {workcase, question} = body
      if (!teams[workcase?.team] || !numbers(workcase.team).includes(workcase.number)) return send({},422)
      const text = workcase.number + (question === direct ? ' 직접 질문 답변' : ' 빠른 질문 답변')
      const response = {text, source:'ERP 원본', workcase, case_focus:[1,0]}
      return route.fulfill({contentType:'application/x-ndjson', body:JSON.stringify(response)+'\n{"done":true}\n'})
    }
    errors.push(req.method() + ' ' + req.url())
    return route.abort()
  })

  const widths = async () => {
    for (const width of [320,390,1366]) {
      await p.setViewportSize({width,height:860})
      assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width, p.url() + ' at ' + width)
      const overflow = await p.locator('.wc,.wc-grid,.wc-detail,.wc-track,.ec-chat,.wc-chat-label').evaluateAll(nodes =>
        nodes.filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className))
      assert.deepEqual(overflow, [], p.url() + ' 내부 가로 넘침 ' + width)
    }
  }
  const title = number => p.locator('.wc-title').getByRole('heading',{name:number,exact:true})
  const choose = number => p.locator('.wc-rows').getByRole('link',{name:number,exact:true}).click()
  const marked = p.locator('.wc-track .evidence')
  const active = p.locator('.wc-track .evidence[aria-pressed=true]')
  const evidence = p.getByRole('region',{name:'선택한 단계의 근거'})
  const quick = p.locator('.wc-ask button').first()
  for (const team of Object.keys(teams)) {
    await p.goto(base + '/#/home')
    const tabs = p.locator('.wc-launch .wc-tabs')
    await tabs.waitFor()
    assert.equal(await tabs.getByRole('link').count(), 5)
    await tabs.getByRole('link',{name:new RegExp(team)}).click()
    const [number, next] = numbers(team)
    await title(number).waitFor()
    assert.equal(await p.locator('.wc-tabs a[aria-current=page] strong').innerText(), team)
    await p.locator('.wc-due').getByText(/인계 3일 지연/).waitFor()
    await p.getByRole('button',{name:'3D 문서',exact:true}).click()
    await p.locator('.wc-spatial .case-block').first().waitFor()
    assert.equal(await p.locator('.wc-spatial .case-due.late').count(),1)
    await widths()
    await p.getByRole('button',{name:'2D 문서',exact:true}).click()
    await p.locator('.wc-track button').nth(1).click()
    await evidence.getByText(number + ' 연결 기록',{exact:true}).waitFor()
    assert.match(await evidence.innerText(), /원본 번호/)
    assert.equal(await evidence.locator('.wc-next p').innerText(), teams[team][4] + ' 확인 필요')
    await p.locator('.wc-track button.limited').click()
    await evidence.getByText('열람 범위 확인',{exact:true}).waitFor()
    assert.match(await p.locator('.wc-stats').innerText(), /미확인\s*0\s*조회 제한\s*1/)
    const prompt = await quick.innerText()
    await quick.click()
    await p.getByText(number + ' 빠른 질문 답변',{exact:true}).waitFor()
    assert.deepEqual(questions.at(-1), {mode:'erp', workcase:{team,number}, question:prompt, history:[]})
    assert.equal(await marked.count(), 2)
    assert.equal(await active.locator('strong').innerText(), teams[team][4])
    if (team === '설계') await widths()
    await choose(next)
    await title(next).waitFor()
    assert.equal(await p.locator('.wc-answer').count(), 0)
    assert.equal(await marked.count(), 0)

    await p.getByRole('link',{name:/직접 질문하기/}).click()
    await p.locator('.wc-chat-label').getByText(team + ' · ' + next,{exact:true}).waitFor()
    const message = p.getByRole('textbox',{name:'메시지'})
    await message.fill(direct)
    await p.getByRole('button',{name:'보내기',exact:true}).click()
    await p.getByText(next + ' 직접 질문 답변',{exact:true}).waitFor()
    assert.deepEqual(questions.at(-1), {mode:'erp', workcase:{team,number:next}, question:direct, history:[]})
    if (team === '생산') await widths()
    await p.getByRole('link',{name:/흐름도에서 답변 근거 보기/}).click()
    await title(next).waitFor()
    await evidence.getByText(next + ' 연결 기록',{exact:true}).waitFor()
    assert.equal(await marked.count(), 2)
    assert.equal(await active.locator('strong').innerText(), teams[team][4])
    await choose(number)
    await title(number).waitFor()
    assert.equal(await marked.count(), 0)
  }
  assert.equal(questions.length, 10)
  const refresh = p.locator('.wc').getByRole('button',{name:'새로고침'})
  deny = 'partial'
  await refresh.click()
  await p.locator('.wc-list .wc-note').filter({hasText:'열람할 수 없는 문서'}).waitFor()
  await title(teams.영업[0]).waitFor()
  assert.deepEqual(await p.locator('.wc-rows a').allTextContents(), [teams.영업[0]])
  assert.equal(await p.locator('.wc-error').count(), 0)
  await widths()
  for (const scope of ['flow','documents']) {
    deny = scope
    await refresh.click()
    await p.locator('.wc-error').filter({hasText:'열람할 수 없습니다'}).waitFor()
    assert.equal(await p.locator('.wc-detail').count(), 0)
    if (scope === 'documents') assert.equal(await p.locator('.wc-rows').count(), 0)
    await widths()
    deny = ''
    await refresh.click()
    await title(teams.영업[0]).waitFor()
    assert.equal(await p.locator('.wc-list .wc-note').count(), 0)
    assert.deepEqual(await p.locator('.wc-rows a').allTextContents(), numbers('영업'))
  }
  assert.deepEqual(errors, [])
  console.log('5개 부서 홈 진입, 단계별 근거, 질문 10회와 근거 복귀, 문서 전환, 부분 목록, 권한 오류·복구, 모바일 너비 확인')
} finally {
  await browser?.close()
  await server.close()
}
