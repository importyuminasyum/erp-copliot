// 실행 중인 독립 시연에서만 7개 직원의 홈, 브리핑, 원본 흐름도 연결을 확인한다.
// 계정 파일·운영 ERP 주소·세션값을 읽거나 저장하지 않는다.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {chromium} from 'playwright-core'

const origin = 'http://127.0.0.1:18250'
const roles = JSON.parse(readFileSync(new URL('../showcase-profiles.json',import.meta.url))).flatMap(g=>g.roles)
const mode = await fetch(origin+'/api/auth/mode',{redirect:'error',signal:AbortSignal.timeout(4000)}).then(r=>r.json())
assert.ok(mode.showcase===true && mode.environment==='production' && mode.mode==='erpnext','독립 시연 환경만 점검할 수 있습니다.')
const browser = await chromium.launch({channel:'chrome'})
try {
  const page = await browser.newPage({viewport:{width:1360,height:860},reducedMotion:'reduce'})
  page.setDefaultTimeout(15000)
  const problems = []
  page.on('pageerror',()=>problems.push('화면 오류'))
  page.on('response',r=>{if (r.status()>=400) problems.push('응답 '+r.status())})
  await page.route('**/*', route=>{
    const req=route.request()
    const url=new URL(req.url())
    const allowed = req.method()==='GET' || (req.method()==='POST' &&
      ['/api/showcase/login','/api/agent/chat','/api/auth/logout'].includes(url.pathname))
    if (url.origin!==origin || !allowed) {
      problems.push('점검 범위 밖 요청')
      return route.abort()
    }
    return route.continue()
  })
  await page.goto(origin)
  const button = name => page.getByRole('button',{name,exact:true})
  const gate = page.locator('.showcase-roles')
  const panel = page.locator('.inbox')
  for (const {key,name} of roles) {
    await gate.waitFor()
    const next=page.waitForResponse(r=>r.url()===origin+'/api/home/inbox' && r.ok())
    await button(name).click()
    const inbox=await (await next).json()
    assert.equal(inbox.scope, 'personal')
    assert.ok(!inbox.sections.assignments.error && !inbox.sections.pending.error,'업무 목록 조회 실패')
    await panel.waitFor()
    await panel.getByRole('status').waitFor({state:'detached'})
    const expected=[...inbox.sections.assignments.items,...inbox.sections.pending.items]
    const shown=await panel.locator('.inbox-doc strong').allTextContents()
    if(expected.length) assert.ok(shown.length>0 && shown.every(num=>expected.some(r=>r.number===num)),'원본 번호 대조 실패')
    assert.equal(await page.getByRole('button',{name:'감사 기록',exact:true}).first().isVisible(),key==='lead')
    if (!['quality','manager','lead'].includes(key)) assert.equal(await page.locator('.lot-label').count(),0)
    // 부서 검색이 실제 배정 문서와 같은 번호로 흐름도·AI 질문을 여는지 대조한다.
    if (expected.length) {
      const {team,number}=expected[0]
      const search=page.locator('.home-lookup')
      await search.getByLabel('검색할 업무 문서').selectOption(team)
      await search.getByLabel('통합 검색').fill(number)
      await search.getByRole('button',{name:'검색',exact:true}).click()
      const row=search.locator('.origin-result').filter({has:page.getByText(number,{exact:true})}).first()
      await row.waitFor()
      for (const [title,path] of [['업무 흐름','flow'],['AI 질문','chat']]) {
        const href=await row.getByRole('link',{name:title,exact:true}).getAttribute('href')
        assert.equal(href,'#/'+path+'?'+new URLSearchParams({task:team,record:number}),'부서 검색 대상 불일치')
      }
    }
    await panel.locator('.inbox-brief').click()
    await button('보내기').click()
    if (expected.length) {
      const link=page.locator('.chat-inbox-links a').first()
      await link.waitFor()
      const href=new URL(await link.getAttribute('href'),origin)
      const ref = new URLSearchParams(href.hash.split('?')[1])
      assert.ok(expected.some(row=>row.number===ref.get('record') && row.team===ref.get('task')),'답변 근거가 개인 업무와 다릅니다.')
      await link.click()
      await page.locator('.wc-detail').waitFor()
      assert.ok((await page.locator('.wc-title').innerText()).includes(ref.get('record')))
    } else {
      await page.locator('.chat-a').getByText(/기준/).first().waitFor()
    }
    await page.getByRole('button',{name:/로그아웃/}).first().click()
    await gate.waitFor()
    assert.equal(await panel.count(),0)
    assert.deepEqual(problems,[])
    console.log('확인',name,'· 배정',inbox.sections.assignments.items.length,'· 미처리',inbox.sections.pending.items.length,
      expected.length ? '· 부서 검색, AI 근거와 흐름도 일치' : '· 표시할 문서 없음')
  }
  console.log('시연 준비 점검 완료 · 첫 화면 기준 · ERP 업무 변경 없음')
} finally { await browser.close() }
