// 사내 전용 격리 빌드와 가상 ERP. 실제 ERP 원본 조회나 변경 요청 처리는 허용하지 않는다.
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const root=process.env.COPILOT_INTERNAL_DIST || '../dist-internal'
const origin='http://localhost:5189'
const user={name:'품질 담당자',usr:'fixture',teams:['품질'],can_approve:true,can_audit:false,roles:[]}
const ref={team:'품질',number:'QI-77'}
const url=origin+'/#/flow?'+new URLSearchParams({task:ref.team,record:ref.number,focus:'1'})
const step={state:'confirmed',facts:['제출된 검사 문서'],action:'입고 기록을 확인하세요.',via:''}
const inspection={...step,label:'입고 검사서',kind:'incoming_inspection',number:ref.number,original:true}
const receipt={...step,label:'입고 전표',kind:'receipt',number:'PR-77',original:true,via:'입고 검사 참조'}
const batch={...step,label:'자재 LOT',kind:'lot',number:'R-77',original:false}
const limited={...step,label:'조회 제한 문서',kind:'receipt',number:null,state:'limited',facts:[],original:false}
const request={id:7,run_id:'fixture',title:'LOT 변경 확인',kind:'lot_block',status:'대기',target:'Batch/R-77',
  summary:'검사 기록 확인',actions:[],created_at:'2026-12-03T05:30Z',evidence:{document:{doc_no:'QC-77'}}}
let lot=batch, response, release
const originals=[],targets=[],errors=[]
const browser=await chromium.launch({channel:'chrome'})
try {
  const p=await browser.newPage({viewport:{width:390,height:850},serviceWorkers:'block',reducedMotion:'reduce'})
  p.setDefaultTimeout(7000)
  p.on('pageerror',err=>errors.push(err.message))
  p.on('popup',()=>errors.push('새 창 열림'))
  await p.route('**/*',async route=>{
    const req=route.request()
    const url=new URL(req.url())
    const key=req.method()+' '+url.pathname
    const send=json=>route.fulfill({json})
    if (url.origin===origin) {
      if (key==='GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        return route.fulfill({path:fileURLToPath(new URL(root+(key==='GET /'?'/index.html':url.pathname),import.meta.url))})
      }
      switch (key) {
        case 'GET /api/auth/mode': return send({environment:'production',mode:'erpnext',roles:[]})
        case 'POST /api/auth/login': return send({token:'fixture',user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/change-requests/summary': return send({pending:2,recovery:0,applied:0})
        case 'GET /api/workcases/documents': return send({numbers:[ref.number],page_size:24,more:false,limited:false})
        case 'GET /api/workcases/flow': return send({...ref,steps:[inspection,receipt,lot,limited]})
        case 'GET /api/workcases/original': {
          if (req.headers().authorization!=='Bearer fixture') errors.push('원본 조회 계정 누락')
          const params=Object.fromEntries(url.searchParams)
          originals.push(params)
          if (response==='abort') return route.abort()
          if (response==='wait') await new Promise(done=>{release=done})
          else if (response) return route.fulfill(response)
          return send({print:'<h2>ERP 인쇄본 '+params.step_number+'</h2><p>승인 여부 확인</p><table><tr><td>측정값 0.38</td></tr></table>'})
        }
        case 'POST /api/agent/chat':
          if (req.postDataJSON().workcase.number!==ref.number) errors.push('선택한 업무 변경')
          return route.fulfill({contentType:'application/x-ndjson',body:JSON.stringify({
            workcase:ref,text:'검사 기록의 측정값을 확인하세요.',case_focus:[0],page:'flow',
          })+'\n{"done":true}\n'})
        case 'GET /api/change-requests':
          targets.push(url.searchParams.get('target'))
          return send([{...request,id:8,target:'Batch/OTHER',title:'다른 LOT 요청'},request])
      }
    }
    errors.push(key)
    return route.abort()
  })
  const track=p.locator('.wc-track button')
  const evidence=p.locator('.wc-evidence')
  const open=p.getByRole('button',{name:'ERP 원본 보기',exact:true})
  const panel=p.getByRole('region',{name:'ERP 원본',exact:true})
  const frame=panel.locator('iframe')
  const close=panel.getByRole('button',{name:/원본 닫기/})
  const retry=panel.getByRole('button',{name:'다시 조회'})
  const reader=async number=>{
    await p.frameLocator('.wc-original iframe').getByText('ERP 인쇄본 '+number).waitFor()
    assert.equal(await frame.getAttribute('sandbox'),'')
    const source=await frame.getAttribute('srcdoc')
    assert.match(source,/default-src 'none'/)
    assert.match(source,/측정값 0.38/)
    assert.ok((await panel.innerText()).includes(number))
  }
  const focus=async()=>{
    await p.waitForFunction(()=>document.activeElement?.classList.contains('wc-evidence'))
    const rect=await evidence.boundingBox()
    assert.ok(rect.y>=0 && rect.y<450,'모바일 근거 영역이 화면에 있어야 합니다.')
  }
  await p.goto(url)
  await p.getByLabel('ERPNext 아이디').fill(user.usr)
  await p.getByLabel('비밀번호').fill('fixture')
  await p.getByRole('button',{name:'로그인'}).click()
  await open.waitFor()
  await focus()
  assert.equal(await track.nth(1).getAttribute('aria-pressed'),'true')
  assert.equal(originals.length,0)
  await open.click()
  await reader(receipt.number)
  assert.deepEqual(originals,[{...ref,index:'1',kind:receipt.kind,step_number:receipt.number}])
  await panel.getByRole('button',{name:'확대'}).click()
  assert.match(await frame.getAttribute('srcdoc'),/zoom:125%/)
  await panel.getByRole('button',{name:'축소'}).click()
  assert.match(await frame.getAttribute('srcdoc'),/zoom:100%/)
  assert.equal(originals.length,1)
  for (const width of [320,390,768,1280]) {
    await p.setViewportSize({width,height:890})
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),width)
    const overflow=await p.locator('.wc,.wc-track,.wc-body,.wc-original,.wc-original-tools').evaluateAll(nodes=>
      nodes.filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.className))
    assert.deepEqual(overflow,[],'원본 열람 가로 넘침 '+width)
    if (process.env.COPILOT_WC_SCREENSHOT && [390,1280].includes(width)) {
      await panel.evaluate(el=>el.scrollIntoView({block:'center'}))
      await p.screenshot({path:process.env.COPILOT_WC_SCREENSHOT+'-'+width+'.png'})
    }
  }
  await close.click()
  assert.equal(await frame.count(),0)
  assert.equal(await track.nth(1).getAttribute('aria-pressed'),'true')
  await p.setViewportSize({width:390,height:850})
  await p.locator('.wc-ask button').first().click()
  await p.locator('.wc-answer').waitFor()
  await focus()
  assert.equal(await track.first().getAttribute('aria-pressed'),'true')
  await open.click()
  await reader(ref.number)
  assert.deepEqual(originals.at(-1),{...ref,index:'0',kind:inspection.kind,step_number:ref.number})
  await track.nth(2).click()
  assert.equal(await frame.count(),0)
  assert.equal(await open.count(),0)
  await track.nth(3).click()
  assert.equal(await open.count(),0)
  await track.first().click()
  response={status:403,json:{detail:'원본 접근 제한'}}
  await open.click()
  await panel.getByText(/열람할 수 없습니다/).waitFor()
  for (const [reply,message] of [
    [{status:404,json:{}},/새로고침/],['abort',/불러오지 못했습니다/],
    [{json:{print:''}},/불러오지 못했습니다/],[{status:502,json:{}},/불러오지 못했습니다/],
  ]) {
    response=reply
    const count=originals.length
    await retry.click()
    await panel.getByText(message).waitFor()
    assert.equal(originals.length,count+1)
    assert.equal(await frame.count(),0)
  }
  response=undefined
  await retry.click()
  await reader(ref.number)
  assert.equal(await p.locator('.wc-answer').count(),1)
  await close.click()
  response='wait'
  await Promise.all([p.waitForRequest(r=>r.url().includes('/workcases/original?')),open.click()])
  await panel.getByRole('status').waitFor()
  await track.nth(1).click()
  release()
  response=undefined
  await open.click()
  await reader(receipt.number)
  assert.doesNotMatch(await frame.getAttribute('srcdoc'),/QI-77/)

  // 품질에서 왔을 때는 현재 LOT를 기준으로 요청을 걸러내고, 승인 카드를 임의로 열지 않는다.
  await evidence.getByRole('link',{name:/LOT R-77 변경 요청/}).click()
  await p.locator('.req-item').waitFor()
  assert.equal(targets.at(-1),'Batch/R-77')
  assert.equal(await p.locator('.req-item').count(),1)
  assert.equal(await p.locator('.cr').count(),0)
  assert.equal(await p.locator('.req-item[aria-pressed=true]').count(),0)
  await p.locator('.req-item').click()
  await p.locator('.cr').waitFor()
  lot={...batch,state:'unknown'}
  await p.goto(url)
  await evidence.getByRole('link',{name:/LOT 미확인.*전체 보기/}).click()
  await p.locator('.req-item').nth(1).waitFor()
  assert.equal(targets.at(-1),null)
  assert.equal(await p.locator('.cr').count(),0)
  await p.getByText(/모든 LOT의 변경 요청입니다/).waitFor()
  assert.deepEqual(errors,[])
  console.log('업무 원본 격리·배율·모바일 근거 포커스·권한과 오류 복구·단계 변경·LOT별 요청 직접 선택 통과')
} finally {
  release?.()
  await browser.close()
}
