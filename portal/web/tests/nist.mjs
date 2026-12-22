import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
import {mkdir} from 'node:fs/promises'

const base='http://127.0.0.1:18350'
const session=await fetch(base+'/api/session/').then(r=>r.json())
assert(session.nist_only && session.mode==='showcase')
const b=await chromium.launch({channel:'chrome',headless:true})
const page=await b.newPage({viewport:{width:1440,height:900}})
const errors=[]
page.on('pageerror',e=>errors.push(e.message))
page.setDefaultTimeout(9000)
const nav=name=>page.getByRole('navigation').getByText(name,{exact:true}).click()
const button=name=>page.getByRole('button',{name,exact:true})
const link=name=>page.getByRole('link',{name,exact:true})
const capture=async name=>{
  if(process.env.CAPTURE){
    await mkdir(process.env.CAPTURE,{recursive:true})
    await page.screenshot({path:process.env.CAPTURE+'/'+name+'.png'})
  }
}
try{
  await page.goto(base+'/flow?team=설계&number=EN-17')
  await button('구매 담당자').click()
  await page.locator('.branches').first().waitFor()
  assert.equal(await page.locator('.branches').count(),3)
  assert.equal(await page.locator('.files button').count(),6)
  assert.match(await page.locator('.strip').innerText(),/4,229/)
  assert.doesNotMatch(await page.locator('body').innerText(),/EN-17|가상|ECN-\d/)
  assert.doesNotMatch(await page.locator('.nist').innerText(),/ECN|ECR|시연 LOT/)
  await capture('nist-flow')
  for(const path of ['engineering/','workcases/overview/','workcases/documents/?team=설계','batch/?lot=R-2412-03','changes/','home/inbox/']){
    const response=await page.request.get(base+'/api/'+path)
    assert.equal(response.status(),404,path)
  }
  const summary=await (await page.request.get(base+'/api/summary/')).json()
  assert.equal(summary.open,0)
  await page.locator('.files button').first().click()
  await link('3D 보기').click()
  await page.locator('.world [data-node]').first().waitFor()
  assert.equal(await page.locator('.world [data-node]').count(),12)
  await capture('nist-space')
  await page.locator('.world [data-node]').filter({hasText:'Plate · 초도 검사'}).first().click()
  await link('원본 FAIL 98건 →').click()
  await page.getByText('측정 결과 98건').waitFor()
  await nav('3D 흐름')
  await page.locator('.world').waitFor()
  await nav('전체 흐름')
  await page.locator('.branches').first().waitFor()
  await page.setViewportSize({width:390,height:844})
  await capture('nist-mobile')
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
  await page.setViewportSize({width:1440,height:900})
  await nav('AI 에이전트')
  await button('원본 FAIL').click()
  await page.getByText(/원본 FAIL은 154건/).waitFor()
  await page.getByLabel('에이전트 질문').fill('최근 작업 도면')
  await button('보내기').click()
  await page.getByText(/해당 ERP 업무 기록이 없습니다/).waitFor()
  assert.equal(await page.locator('.drawing').count(),0)
  await nav('검토 게시판')
  await page.getByText('검토 글 0건').waitFor()
  assert.deepEqual(errors,[])
  console.log('NIST-only · 2D/3D · 12 nodes · 98 exact results · mobile · agent · isolation OK')
}catch(e){
  console.log((await page.locator('body').innerText()).slice(-640))
  await capture('nist-error')
  throw e
}finally{
  if(await button('로그아웃').isVisible())await button('로그아웃').click()
  await b.close()
}
