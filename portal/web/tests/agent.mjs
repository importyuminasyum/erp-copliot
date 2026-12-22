import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
const base='http://127.0.0.1:18350'
const b=await chromium.launch({channel:'chrome',headless:true})
const p=await b.newPage({viewport:{width:1500,height:940}})
const errors=[]
p.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,160))})
p.on('pageerror',e=>{console.log(e.message);errors.push(e.message)})
p.setDefaultTimeout(10000)
const btn=name=>p.getByRole('button',{name,exact:true})
const snap=async name=>p.screenshot({path:'../.state/ui/'+name+'.png'})
async function login(rx) {
  await p.getByRole('button',{name:rx}).click()
  await p.locator('.feature').waitFor()
}
try {
  await p.goto(base)
  await login(/구매 담당자/)
  await p.getByRole('navigation').getByText('AI 에이전트').click()
  const send=async q=>{
    const count=await p.locator('.exchange').count()
    await p.getByLabel('에이전트 질문').fill(q)
    const req=p.waitForRequest(r=>r.url().endsWith('/api/agent/chat/'))
    await btn('보내기').click()
    await p.locator('.exchange').nth(count).waitFor({timeout:58000})
    return (await req).postDataJSON()
  }
  await snap('agent-start')
  await send('최근 작업 도면')
  assert.match(await p.locator('.drawing').first().innerText(),/JM-3/)
  await btn('원본 보기').first().click()
  await p.locator('.side-pane canvas').waitFor()
  await snap('unified')
  await btn('닫기').click()
  await send('미처리 문서')
  await send('발주서 대조 방법')
  assert.match(await p.locator('.exchange .preserve').last().innerText(),/구매 문서 대조/)
  await send('전체 업무 흐름')
  assert.equal(await p.locator('.department').count(),5)
  await p.locator('.department a.entry').first().waitFor()
  assert.equal(await p.locator('.drawing').count(),1)
  console.log('drawings, inbox, guide and overview OK')
  if(process.env.CHECK_MODEL){
    const req=await send('안녕하세요 한 줄로 인사해 줘')
    assert.deepEqual(req.history,[])
    const answer=await p.locator('.exchange .preserve').last().innerText()
    console.log('chat',answer.slice(0,120))
    assert.match(answer,/[가-힣]/)
    assert.doesNotMatch(answer,/[\u3400-\u9fff]/)
  }
  if(process.env.SAMPLES){
    const folder=process.env.SAMPLES+'/구매대조/'
    await btn('엑셀 양식 채우기').click()
    await p.getByLabel('채울 양식',{exact:true}).setInputFiles(folder+'03_거래명세서_일치.xlsx')
    await p.getByLabel('입력 방식').selectOption('file')
    await p.getByLabel('가져올 원본',{exact:true}).setInputFiles(folder+'02_발주서_수량오류.xlsx')
    await btn('항목 불러오기').click()
    await p.getByLabel('F열 연결').selectOption('manual')
    await p.getByLabel('F열 입력값').fill('  lot-test ')
    await p.getByLabel('F열 전처리').selectOption('trim')
    await btn('변경 내용 미리보기').click()
    await p.locator('.preview').waitFor()
    assert.equal(await p.locator('.preview tbody tr').count(),3)
    assert(await btn('작성본 다운로드').isDisabled())
    await p.locator('.preview input').check()
    const [file]=await Promise.all([p.waitForEvent('download'),btn('작성본 다운로드').click()])
    assert.equal(await file.failure(),null)
    assert.match(file.suggestedFilename(),/_작성본.xlsx$/)
    await p.getByLabel('F열 입력값').fill('changed')
    assert.equal(await p.locator('.preview').count(),0)
    await p.getByLabel('입력 방식').selectOption('paste')
    await p.getByLabel('붙여넣을 내용').fill('품번: JM-3\n수량: 012')
    await btn('항목 불러오기').click()
    await btn('변경 내용 미리보기').click()
    await p.locator('.preview').waitFor()
    assert.match(await p.locator('.preview').innerText(),/JM-3/)
    await snap('sheet')
    await p.setViewportSize({width:390,height:844})
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
    await p.setViewportSize({width:1500,height:940})
    console.log('Excel to template, manual, text, preview, download and mobile OK')
  }
  await btn('새 대화').click()
  if(process.env.CHECK_SCAN){
    await p.getByLabel('파일 첨부',{exact:true}).setInputFiles(process.env.CHECK_SCAN==='1'?'../../backend/samples/QC-2412-003_재검사_불합격.pdf':process.env.CHECK_SCAN)
    await p.getByLabel('처리 방식').selectOption('scan')
    await btn('보내기').click()
    await p.getByLabel('1쪽 판독 내용').waitFor({timeout:35000})
    if(await p.getByRole('alert').count())throw Error(await p.getByRole('alert').first().innerText())
    assert(await btn('확인한 내용 검사').isDisabled())
    assert.match(await p.getByLabel('1쪽 판독 내용').inputValue(),/QC[- ]?\d{4}/)
    await p.getByRole('checkbox').check()
    await btn('확인한 내용 검사').click()
    await p.locator('.scan-result').waitFor()
    const result=await p.locator('.scan-result').innerText()
    console.log('scan',result.slice(0,300))
    assert.match(result,/QC-\d{4}/)
    if(process.env.CHECK_SCAN==='1'){
      assert.match(result,/RD-80/)
      assert.match(result,/1\.4 arcmin · 불합격/)
    }
    await p.getByLabel('1쪽 판독 내용').fill('내용 변경')
    assert(await btn('확인한 내용 검사').isDisabled())
    assert.equal(await p.locator('.scan-result').count(),0)
  }
  await p.getByRole('navigation').getByText('업무 흐름').click()
  await p.getByRole('link',{name:'전체 흐름',exact:true}).click()
  await p.locator('.department .entry').first().waitFor()
  await snap('overview')
  await p.locator('.department .entry').first().click()
  await p.locator('.steps').waitFor()
  assert.deepEqual(errors,[])
}catch(e){
  console.log((await p.locator('body').innerText()).slice(-620))
  await snap('agent-error')
  throw e
}finally{
  if(await btn('로그아웃').isVisible()){
    await btn('로그아웃').click()
    await p.locator('.roles').waitFor()
  }
  await b.close()
}
