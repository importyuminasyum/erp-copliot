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
  await btn('업무 안내').click()
  await btn('발주서 대조 방법').click()
  await btn('보내기').click()
  assert.match(await p.locator('.exchange .preserve').innerText(),/구매 문서 대조/)
  console.log('guide OK')
  if(process.env.CHECK_MODEL){
    await btn('일반 대화').click()
    await p.getByLabel('일반 질문').fill('안녕하세요 한 줄로 인사해 줘')
    await btn('보내기').click()
    await p.locator('.exchange,[role=alert]').first().waitFor({timeout:58000})
    const answer=await p.locator('.exchange .preserve').innerText()
    console.log('chat',answer.slice(0,120))
    assert.match(answer,/[가-힣]/)
    assert.doesNotMatch(answer,/[\u3400-\u9fff]/)
  }
  if(process.env.CHECK_SCAN){
    await btn('스캔 인식').click()
    await p.getByLabel('스캔 파일').setInputFiles(process.env.CHECK_SCAN==='1'?'../../backend/samples/QC-2412-003_재검사_불합격.pdf':process.env.CHECK_SCAN)
    await btn('문자 인식').click()
    await p.locator('textarea,[role=alert]').first().waitFor({timeout:35000})
    if(await p.getByRole('alert').count())throw Error(await p.getByRole('alert').first().innerText())
    assert(await btn('확인한 내용 검사').isDisabled())
    assert.match(await p.locator('textarea').first().inputValue(),/QC[- ]?\d{4}/)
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
    await p.locator('textarea').first().fill('내용 변경')
    assert(await btn('확인한 내용 검사').isDisabled())
    assert.equal(await p.locator('.scan-result').count(),0)
  }
  assert.deepEqual(errors,[])
}finally{
  if(await btn('로그아웃').isVisible()){
    await btn('로그아웃').click()
    await p.locator('.roles').waitFor()
  }
  await b.close()
}
