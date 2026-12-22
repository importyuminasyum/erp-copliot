import { chromium } from 'playwright-core'
import { strict as assert } from 'node:assert'
import { resolve } from 'node:path'
import { mkdir, readdir } from 'node:fs/promises'

const base='http://127.0.0.1:18350'
const mode=await fetch(base+'/api/session/').then(r=>r.json())
assert.equal(mode.mode,'showcase')
const browser=await chromium.launch({channel:'chrome',headless:true})
const p=await browser.newPage({viewport:{width:1320,height:880}})
p.setDefaultTimeout(10000)
const problems=[]
p.on('pageerror',err=>{problems.push(err.message);console.error(err.message)})
const btn=(name)=>p.getByRole('button',{name,exact:true})
const nav=(name)=>p.getByRole('navigation').getByText(name,{exact:true}).click()
const capture=async(name)=>{
  if (process.env.CAPTURE) {
    await mkdir(process.env.CAPTURE,{recursive:true})
    await p.screenshot({path:resolve(process.env.CAPTURE,name+'.png'),fullPage:true})
  }
}
const noOverflow=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
try{
  await p.goto(base)
  await p.locator('.roles').waitFor()
  await capture('login')
  await p.getByRole('button',{name:/구매 담당자/}).click()
  await p.locator('a.task').first().waitFor()
  await p.getByText('4,229',{exact:true}).waitFor()
  await capture('home')
  await p.locator('a.task').first().click()
  await btn('ERP 원본 보기').click()
  await p.locator('.printed').waitFor()
  await btn('근거와 함께 답변 받기').click()
  await p.locator('.preserve').waitFor()
  await capture('flow')
  assert.ok(await p.locator('.steps .focus').count())
  await nav('제조 실측')
  await p.locator('input[type=search]').fill('117 Plate Cone')
  await btn('검색').click()
  await p.locator('tbody a').filter({hasText:'Cone Angle 3'}).first().click()
  await p.getByText(/0.047/).waitFor()
  await p.locator('aside a.task').first().waitFor()
  assert.equal(await p.locator('aside a.task').count(),3)
  await btn('질문하기').click()
  await p.locator('[role=status]').getByText(/분류/).waitFor({timeout:35000})
  assert.ok((await p.locator('[role=status]').innerText()).includes('0.047'))
  await capture('measurement')
  console.log('실측 질문', (await p.locator('[role=status] small').innerText()).split(' · ')[0])
  await p.setViewportSize({width:390,height:844})
  await noOverflow()
  await capture('mobile')
  await nav('검토 게시판')
  await p.locator('a.task').first().click()
  await btn('답글').first().waitFor()
  await noOverflow()
  console.log('구매 홈 · 흐름 · 원본 · 질문 · 실측 검색 · 추천 · 댓글 · 모바일 OK')
  await p.setViewportSize({width:1320,height:880})
  await nav('AI 에이전트')
  await btn('질문 보내기').click()
  await p.locator('.answer .preserve').waitFor()
  await btn('성적서 검사').click()
  const input=p.locator('input[type=file]')
  await input.setInputFiles('../../backend/samples/QC-2412-003_재검사_불합격.pdf')
  await btn('검사 시작').click()
  await p.locator('.answer h2').filter({hasText:'불합격'}).waitFor()
  await capture('pdf')
  if(process.env.SAMPLES){
    const dir=resolve(process.env.SAMPLES,'구매대조')
    await btn('구매 문서 대조').click()
    for(const file of (await readdir(dir)).filter(f=>/\.(pdf|xlsx)$/.test(f))){
      await input.setInputFiles(resolve(dir,file))
      const wait=p.waitForResponse(r=>r.url().endsWith('/api/agent/compare/'))
      await btn('ERP와 대조').click()
      const result=await (await wait).json()
      assert.equal(result.counts?.['불일치']||0, file.startsWith('02')?2:file.startsWith('04')?1:0)
      assert.ok(result.counts?.['일치']>0)
      console.log(file,result.counts)
    }
    await btn('ERP와 대조').waitFor()
  }
  await btn('로그아웃').click()
  await p.getByRole('button',{name:/품질 승인자/}).click()
  await p.locator('a.task').first().waitFor()
  await nav('업무 흐름')
  await btn('시연 LOT 보기').click()
  await p.locator('.trace g').first().click()
  await btn('경로 고정 해제').waitFor()
  await capture('lot')
  await btn('로그아웃').click()
  await p.locator('.roles').waitFor()
  assert.deepEqual(problems,[])
  console.log('질문 · PDF 검사 · LOT 고정 · 로그아웃 OK')
}catch(e){
  console.error((await p.locator('body').innerText()).slice(0,430))
  await capture('error')
  throw e
}finally{
  if(await btn('로그아웃').isVisible()) await btn('로그아웃').click().catch(()=>{})
  await browser.close()
}
