// 사내·시연 빌드의 보고서를 모의 감사 데이터로 확인한다. 실제 서버로 가는 요청은 차단한다.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const site='http://localhost:5189'
const source='TEST-PRIVATE-DOC'
const actor='audit-fixture@example.test'
const privateData=/TEST-PRIVATE|audit-fixture|example\.test|todo_id|version|미공개 사유/
const start={7:'2026-12-17',30:'2026-11-24'}
const fields=[
  ['변경 요청과 최초 반영','changes',{
    created:'요청 생성',approved:'승인',rejected:'거절',blocked:'결재 차단',review_requested:'영향 변경 재검토',
    applied:'ERP 반영',partial:'부분 반영',unverified:'반영 확인 필요',failed:'반영 실패',
  }],
  ['ERP 반영 재확인','recovery',{
    requested:'재확인 요청',held:'재확인 보류',applied:'반영 확인',partial:'부분 반영',
    unverified:'확인 필요',failed:'실패',
  }],
  ['개인 배정 처리','assignments',{
    requested:'완료 요청',completed:'완료 확인',unverified:'결과 미확인',open:'미완료 확인',
    denied:'권한 거절',changed:'배정 변경',blocked:'처리 전 차단',rechecked_closed:'재조회 시 완료',
    rechecked_open:'재조회 시 미완료',recheck_failed:'재조회 실패',
  }],
]

function figures(days,empty=false) {
  const until='2026-12-23T16:23:45.123Z'
  const since=new Date(Date.parse(until)-days*86400000).toISOString()
  const originals=empty ? 0 : days===7 ? 1234 : 3270
  const data={days,since,until,originals,events:originals,actor,reason:'미공개 사유',todo_id:'TEST-PRIVATE-1'}
  let n=days
  for (const [,kind,names] of fields) {
    data[kind]={}
    for (const key of Object.keys(names)) {
      const amount=empty ? 0 : ++n
      data[kind][key]=amount
      data.events+=amount
    }
  }
  data.changes.document=source
  return data
}

async function csv(page,save,context,data) {
  const [file]=await Promise.all([page.waitForEvent('download'),save.click()])
  const days=data.days
  assert.equal(file.suggestedFilename(),'ERP-Copilot-'+context.replaceAll(' ','')+'-2026-12-24-'+days+'일.csv')
  const bytes=await readFile(await file.path())
  assert.deepEqual([...bytes.subarray(0,3)],[239,187,191],'엑셀 한글 인식용 UTF-8 BOM')
  const text=new TextDecoder('utf-8',{fatal:true}).decode(bytes)
  assert.doesNotMatch(text,privateData)
  const [header,...rows]=text.trimEnd().split(/\r?\n/).map(line=>line.split(','))
  assert.deepEqual(header,['환경','기간(일)','시작 포함(KST)','종료 제외(KST)','구분','감사 이벤트','횟수'])
  assert.equal(rows.length,26)
  const common=[context,String(days),start[days]+' 01:23:45','2026-12-24 01:23:45']
  const expected=[[...common,'원본','원본 등록',String(data.originals)]]
  for (const [group,kind,names] of fields) {
    for (const [key,name] of Object.entries(names)) expected.push([...common,group,name,String(data[kind][key])])
  }
  assert.deepEqual(rows,expected)
  assert.equal(rows.reduce((n,row)=>n+Number(row[6]),0),data.events)
  await file.delete()
}

async function test(browser,showcase) {
  const dist=showcase ? process.env.COPILOT_SHOWCASE_DIST || '../dist-showcase'
    : process.env.COPILOT_INTERNAL_DIST || '../dist-internal'
  const context=showcase?'시연용 가상 회사':'사내 운영'
  const user={name:'감사 담당자',usr:actor,roles:[],teams:['관리'],can_approve:false,can_audit:true}
  const log={id:41,at:'2026-12-21T11:30:00Z',actor,action:'변경 요청 승인',target:source,
    detail:{change_request_id:17,reason:'미공개 사유',version:'TEST-PRIVATE-VERSION'}}
  const page=await browser.newPage({viewport:{width:1280,height:960},serviceWorkers:'block',timezoneId:'UTC',acceptDownloads:true})
  page.setDefaultTimeout(7000)
  const errors=[],calls=[]
  let reply
  page.on('pageerror',e=>errors.push(e.message))
  await page.route('**/*',route=>{
    const req=route.request()
    const url=new URL(req.url())
    const key=req.method()+' '+url.pathname
    const send=json=>route.fulfill({json})
    if (url.origin===site) {
      if (key==='GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        return route.fulfill({path:fileURLToPath(new URL(dist+(key==='GET /'?'/index.html':url.pathname),import.meta.url))})
      }
      switch (key) {
        case 'GET /api/auth/mode': return send({environment:'production',mode:'erpnext',showcase})
        case 'POST /api/auth/login': return send({token:'fixture',user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/change-requests/summary': return send({pending:0,recovery:0,applied:1})
        case 'GET /api/audit-logs': return send([log])
        case 'GET /api/audit-logs/pilot-report': {
          if (req.headers().authorization!=='Bearer fixture') errors.push('감사 계정 누락')
          const days=Number(url.searchParams.get('days'))
          if (![7,30].includes(days) || url.search!=='?days='+days) errors.push('집계 기간 이외의 조건이 전달됨')
          calls.push(days)
          return reply ? route.fulfill(reply) : send(figures(days))
        }
      }
    }
    errors.push(key)
    return route.abort()
  })

  await page.goto(site+'/#/audit')
  if (showcase) await page.locator('.showcase-foot summary').click()
  await page.getByLabel('ERPNext 아이디').fill(actor)
  await page.getByLabel('비밀번호').fill('fixture')
  await page.getByRole('button',{name:'로그인',exact:true}).click()
  const open=page.getByRole('button',{name:'운영 보고서',exact:true})
  const dialog=page.getByRole('dialog',{name:'운영 보고서'})
  const period=n=>dialog.getByRole('button',{name:'최근 '+n+'일'})
  const save=dialog.getByRole('button',{name:'집계 CSV 저장'})
  const retry=dialog.getByRole('button',{name:'다시 조회'})
  await page.getByRole('link',{name:/요청 #17 이력/}).click()
  await page.locator('.audit-context').waitFor()
  assert.equal(await open.count(),0)
  await page.getByRole('link',{name:'전체 기록',exact:true}).click()
  await page.getByLabel('감사 기록 검색').fill('없는 검색어')
  assert.equal(calls.length,0)
  await open.click()
  await dialog.locator('.pilot-summary').waitFor()
  assert.deepEqual(calls,[7])
  assert.ok((await dialog.locator('.pilot-header').innerText()).includes(context))
  assert.equal(await period(7).getAttribute('aria-pressed'),'true')
  assert.match(await dialog.locator('.pilot-period').innerText(),/2026-12-17 01:23:45.*2026-12-24 01:23:45.*한국 시각/)
  assert.doesNotMatch(await dialog.innerText(),privateData)
  assert.equal(await dialog.locator('dl dd').count(),25)
  assert.deepEqual(await dialog.locator('.pilot-summary b').allTextContents(),['1,234회','8회','13회','24회'])
  for (const [label,value] of [['결재 차단',figures(7).changes.blocked],['처리 전 차단',figures(7).assignments.blocked]]) {
    const entry=dialog.locator('dl>div.attention').filter({has:page.getByText(label,{exact:true})})
    assert.equal(await entry.locator('dd').innerText(),value+'회')
  }
  for (const width of [320,390,768,1280]) {
    await page.setViewportSize({width,height:960})
    const overflow=await page.locator('html,.audit-view,.pilot-report,.pilot-header,.pilot-period,.pilot-summary>div,.pilot-columns section,.pilot-columns dl>div').evaluateAll(nodes=>
      nodes.filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.className||n.tagName))
    assert.deepEqual(overflow,[],context+' 가로 넘침 '+width)
    const rect=await dialog.boundingBox()
    assert.ok(rect.x>=0 && rect.x+rect.width<=width)
    if (process.env.COPILOT_PILOT_SCREENSHOT && (width===390 || width===1280)) {
      await page.screenshot({path:process.env.COPILOT_PILOT_SCREENSHOT+'-'+(showcase?'showcase':'internal')+'-'+width+'.png'})
    }
  }
  await csv(page,save,context,figures(7))
  await period(30).click()
  await dialog.getByText(/2026-11-24 01:23:45/).waitFor()
  assert.equal(await period(30).getAttribute('aria-pressed'),'true')
  assert.deepEqual(calls,[7,30])
  await csv(page,save,context,figures(30))
  reply={json:figures(7,true)}
  await period(7).click()
  await dialog.getByText(/집계할 감사 기록이 없습니다/).waitFor()
  assert.ok(await save.isDisabled())
  assert.equal(await dialog.locator('.pilot-summary').count(),0)

  // 조회 실패나 검증 실패가 이전 기간의 결과나 내보내기 버튼을 남기면 안 된다.
  const negative=figures(30)
  negative.events-=negative.assignments.completed+1
  negative.assignments.completed=-1
  const bad=[
    {status:403,json:{detail:'미공개 사유'}},
    {json:figures(7)},
    {json:{...figures(30),since:figures(7).since}},
    {json:{...figures(30),events:1}},
    {json:negative},
  ]
  for (const [index,item] of bad.entries()) {
    reply=item
    const before=calls.length
    await Promise.all([
      page.waitForResponse(r=>r.url().endsWith('/audit-logs/pilot-report?days=30')),
      (index===0 ? period(30) : retry).click(),
    ])
    await dialog.getByRole('alert').waitFor()
    assert.equal(calls.length,before+1)
    assert.doesNotMatch(await dialog.innerText(),privateData)
    assert.equal(await save.count(),0)
    assert.equal(await dialog.locator('.pilot-summary').count(),0)
  }
  reply=undefined
  await retry.click()
  await dialog.locator('.pilot-summary').waitFor()
  assert.equal(await dialog.getByRole('alert').count(),0)
  assert.ok(await save.isEnabled())
  assert.equal(calls.at(-1),30)
  await dialog.getByRole('button',{name:'닫기'}).click()
  await dialog.waitFor({state:'hidden'})
  assert.equal(await page.getByLabel('감사 기록 검색').inputValue(),'없는 검색어')
  assert.deepEqual(errors,[])
  await page.close()
  console.log(context+' · 집계 기간, 결재·배정 차단 구분, 26행 CSV 및 정보 제외, 빈 결과·오류·재조회, 모바일 너비 통과')
}

const browser=await chromium.launch({channel:'chrome'})
try {
  await test(browser,false)
  await test(browser,true)
} finally {
  await browser.close()
}
