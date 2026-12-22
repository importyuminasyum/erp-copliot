// ERP 변경이 제한된 사내 계정과 일반 계정을 모의한다. 모의 API 이외의 모든 요청은 차단한다.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const dist=process.env.COPILOT_INTERNAL_DIST || '../dist-internal'
const site='http://localhost:5189'
const user={name:'품질 담당자',usr:'fixture',roles:['Quality Manager'],teams:['품질'],
  can_approve:true,can_audit:true,erp_read_only:true}
const empty={items:[],limited:false,more:false,error:false}
const assignment={team:'품질',title:'품질 검사서',number:'QI-7',kind:'assigned',priority:'normal',from_team:null,
  reason:'품질 확인',action:'측정값을 확인하세요.',due:null,todos:[
    {todo_id:'TODO-7',version:'a'.repeat(64),kind:'assigned',priority:'normal',from_team:null,due:null},
  ]}
const pending={id:7,run_id:'aabbccddee11',status:'대기',kind:'lot_block',target:'Batch/R-71',title:'LOT 사용 중지',
  summary:'검사 근거 확인',created_at:'2026-12-01T01:00Z',actions:[{type:'block_batch',label:'LOT 사용 중지'}],
  evidence:{document:{doc_no:'QC-7'}}}
const recovery={...pending,id:8,status:'부분 반영',target:'Batch/R-72',decided_by:'기존 검토자',
  erp_result:[{action:'LOT 사용 중지',ok:true,detail:'사용 중지 확인'}]}
const impact={summary:{shipped:1,customers:1}}
const revised={...pending,id:9,target:'Batch/R-73',evidence:{...pending.evidence,impact,
  review:{version:1,previous_at:pending.created_at,before:impact,previous_qty:10},stock_qty:8}}
const run={run_id:pending.run_id,status:'done',file_name:'QC-7.pdf',steps:[],change_request_id:7,waiting_for_approval:true,
  judgment:{verdict:'불합격',checks:[],agrees_with_doc:null},extraction:{fields:{doc_no:'QC-7',lot_no:'R-71'}}}
const errors=[]
let analyses=0
let separate=false
let runOnly=false
const other={...pending,id:10,target:'Batch/R-74',title:'다른 직원이 등록한 요청'}
const decision=item=>separate ? {...item,decision_restricted:true} : item
const browser=await chromium.launch({channel:'chrome'})
try {
  const page=await browser.newPage({viewport:{width:1280,height:900},serviceWorkers:'block'})
  page.setDefaultTimeout(7000)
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
        case 'GET /api/auth/mode': return send({environment:'production',mode:'erpnext',roles:[],...(separate && {separate_approval:true})})
        case 'POST /api/auth/login': return send({token:'fixture',user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/agent/samples':
        case 'GET /api/agent/recent':
        case 'GET /api/batches': return send([])
        case 'GET /api/home/inbox': return send({scope:'personal',teams:user.teams,can_review:true,
          sections:{assignments:{...empty,items:[assignment]},pending:empty}})
        case 'GET /api/change-requests/summary': return send({pending:separate?3:2,recovery:1,applied:0})
        case 'GET /api/change-requests': return send(separate
          ? [decision(pending),decision(recovery),decision(revised),other] : [pending,recovery,revised])
        case 'GET /api/change-requests/7': return send(runOnly ? pending : decision(pending))
        case 'GET /api/agent/runs/'+pending.run_id: return send(runOnly ? decision(run) : run)
        case 'POST /api/agent/runs':
          analyses++
          return send(run)
      }
    }
    errors.push(key)
    return route.abort()
  })

  const inbox=page.locator('.inbox')
  const card=page.locator('.cr')
  const button=name=>page.getByRole('button',{name,exact:true})
  const disabled=async name=>{
    await button(name).waitFor()
    assert.ok(await button(name).isDisabled(),name+' 비활성화')
  }
  const checkApproval=async()=>{
    await card.getByRole('note').getByText('ERP 조회 전용').waitFor()
    await disabled('승인하고 ERP 반영')
    await disabled('거절')
    assert.ok(await card.getByPlaceholder('메모 / 거절 사유').isDisabled())
    assert.doesNotMatch(await card.innerText(),/승인 권한 없음/)
  }
  async function widths() {
    for (const width of [320,390,768,1280]) {
      await page.setViewportSize({width,height:900})
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width)
      assert.deepEqual(await page.locator('.audit-context,.inbox,.cr,.decide').evaluateAll(nodes=>
        nodes.filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.className)),[],'가로 넘침 '+width)
    }
  }

  await page.goto(site+'/#/home')
  await page.getByLabel('ERPNext 아이디').fill('fixture')
  await page.getByLabel('비밀번호').fill('fixture')
  await button('로그인').click()
  await inbox.getByText('QI-7').waitFor()
  const note=page.locator('.home-view').getByRole('note')
  assert.match(await note.innerText(),/ERP 조회 전용[\s\S]*문서.*분석 결과.*변경 요청.*처리 기록.*코파일럿에 저장/)
  assert.equal(await button('배정 완료').count(),0)
  assert.doesNotMatch(await inbox.innerText(),/승인 여부를 결정/)
  assert.ok(await button('감사 기록').isVisible())
  for (const [selector,view] of [['.inbox-flow','flow'],['.inbox-chat','chat']]) {
    assert.equal(await inbox.locator(selector).getAttribute('href'),
      '#/'+view+'?'+new URLSearchParams({task:'품질',record:'QI-7'}))
  }
  await widths()
  if (process.env.COPILOT_READONLY_SCREENSHOT) await page.screenshot({path:process.env.COPILOT_READONLY_SCREENSHOT+'-home.png'})
  await inbox.locator('[href="#/requests?id=7"]').click()
  await checkApproval()
  assert.ok(await page.getByRole('link',{name:/요청 #7 감사 기록/}).isVisible())
  assert.ok(await page.getByRole('link',{name:/흐름도에서 요청 보기/}).isVisible())
  assert.ok(await page.getByRole('link',{name:/판정 근거 질문하기/}).isVisible())
  await widths()
  if (process.env.COPILOT_READONLY_SCREENSHOT) await page.screenshot({path:process.env.COPILOT_READONLY_SCREENSHOT+'-request.png'})
  await page.locator('.req-item').filter({hasText:'#8 '}).click()
  await disabled('ERP 확인 후 누락 기록만 반영')
  assert.ok(await card.getByPlaceholder('재처리 사유').isDisabled())
  assert.match(await card.innerText(),/사용 중지 확인/)
  await page.locator('.req-item').filter({hasText:'#9 '}).click()
  await disabled('변경 확인 후 승인하고 ERP 반영')
  await disabled('거절')
  assert.ok(await card.getByRole('checkbox').isDisabled())
  await page.getByRole('link',{name:/성적서 검사 결과 보기/}).click()
  await page.locator('.agent-grid').waitFor()
  await checkApproval()
  assert.ok(await page.getByRole('link',{name:/이 결과 질문하기/}).isVisible())
  assert.ok(await button('성적서 PDF 선택 후 검사').isEnabled())
  assert.equal(analyses,0)
  await page.locator('input[type=file]').setInputFiles({name:'fixture.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.4\n%%EOF')})
  await page.waitForFunction(()=>document.querySelector('.agent-grid .cr')!==null)
  await checkApproval()
  assert.equal(analyses,1)

  // 서버가 알려 주는 현재 상태를 따른다. 원래 승인자·감사자 역할은 그대로 유지한다.
  user.erp_read_only=false
  await page.reload()
  await card.waitFor()
  await page.locator('.decide .primary:enabled').waitFor()
  assert.ok(await button('거절').isEnabled())
  await button('업무 홈').click()
  await button('배정 완료').waitFor()
  assert.equal(await note.count(),0)

  // 요청별 제한은 ERP 조회 전용과 독립적이다. 다른 직원의 요청과 내 배정은 계속 처리할 수 있다.
  separate=true
  await page.reload()
  await button('배정 완료').waitFor()
  const limited=inbox.locator('[href="#/requests?id=7"]')
  await limited.waitFor()
  assert.match(await inbox.innerText(),/등록자와 다른 승인자/)
  assert.equal(await note.count(),0)
  await limited.click()
  const separation=card.getByText('요청자와 승인자 분리',{exact:true})
  await separation.waitFor()
  assert.match(await card.innerText(),/등록자를 확인할 수 없으면 관리자에게 문의/)
  assert.doesNotMatch(await card.innerText(),/승인 권한 없음|ERP 조회 전용/)
  assert.ok(await page.getByRole('link',{name:/요청 #7 감사 기록/}).isVisible())
  await disabled('승인하고 ERP 반영')
  await disabled('거절')
  assert.ok(await card.getByPlaceholder('메모 / 거절 사유').isDisabled())
  await widths()
  if (process.env.COPILOT_READONLY_SCREENSHOT) await page.screenshot({path:process.env.COPILOT_READONLY_SCREENSHOT+'-separate.png'})
  await page.locator('.req-item').filter({hasText:'#8 '}).click()
  await disabled('ERP 확인 후 누락 기록만 반영')
  assert.ok(await separation.isVisible())
  assert.match(await card.innerText(),/기존 검토자/)
  await page.locator('.req-item').filter({hasText:'#9 '}).click()
  await disabled('변경 확인 후 승인하고 ERP 반영')
  assert.ok(await card.getByRole('checkbox').isDisabled())
  await page.locator('.req-item').filter({hasText:'#10 '}).click()
  await card.locator('.decide .primary:enabled').waitFor()
  assert.ok(await button('거절').isEnabled())
  assert.equal(await separation.count(),0)
  await page.locator('.req-item').filter({hasText:'#7 '}).click()
  await page.getByRole('link',{name:/성적서 검사 결과 보기/}).click()
  await page.locator('.agent-grid').waitFor()
  await separation.waitFor()
  await disabled('승인하고 ERP 반영')
  await disabled('거절')
  assert.equal(analyses,1)
  // 같은 요청을 가리키는 검사 실행에만 제한이 명시되어도 결정할 수 없다.
  runOnly=true
  await page.reload()
  await separation.waitFor()
  await disabled('승인하고 ERP 반영')
  await disabled('거절')

  // 두 정책이 동시에 적용된 요청에는 조회 전용 사유부터 안내한다.
  user.erp_read_only=true
  await page.reload()
  await checkApproval()
  assert.equal(await separation.count(),0)
  await button('업무 홈').click()
  await inbox.getByText('QI-7').waitFor()
  assert.ok(await note.isVisible())
  assert.equal(await button('배정 완료').count(),0)
  assert.deepEqual(errors,[])
  console.log('ERP 조회 전용, 요청자·승인자 분리, 승인·거절·재확인 차단, 타인 요청과 조회·감사 권한 및 모드 복원 통과')
} finally {
  await browser.close()
}
