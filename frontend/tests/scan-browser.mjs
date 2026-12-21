import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import { fileURLToPath } from "node:url"
const root = name => fileURLToPath(new URL("../../"+name,import.meta.url))
const b=await chromium.launch({channel:'chrome',headless:true})
try{
const doc=await b.newPage({viewport:{width:1150,height:850}})
const order=(await readFile(root('docs/p2-examples/demo-order-difference.csv'),'utf8')).replaceAll(',', '    ')
await doc.setContent('<html lang="ko"><body style="padding:55px"><pre style="border-top:5px solid #14456a;font:32px/2.3 sans-serif;padding:18px">'+order+'</pre></body></html>')
const png=await doc.screenshot()
await doc.setContent('<img src="data:image/png;base64,'+png.toString('base64')+'" width="680">')
const pdf=await doc.pdf({format:'A4'})
const p=await b.newPage({viewport:{width:1440,height:920}})
p.setDefaultTimeout(75000)
const requests=[],errors=[]
p.on('request',r=>{if(r.method()==='POST')requests.push(new URL(r.url()).pathname)})
p.on('pageerror',e=>errors.push(e.message))
await p.goto('http://localhost:5173/#/scan')
const button=name=>p.getByRole('button',{name,exact:true})
async function submit(file) {
 const promise=p.waitForResponse(r=>r.url().endsWith('/agent/scan'))
 await p.locator('.scan-upload input').setInputFiles(file)
 const r=await promise
 const data=await r.json()
 if(!r.ok) throw Error(data.detail)
 console.log(r.status(),data.kind,data.pages[0].lines.length)
 await p.locator('.scan-sheet img').waitFor()
}
await submit({name:'order-scan.pdf',mimeType:'application/pdf',buffer:pdf})
await p.locator('.scan-sheet button').first().click()
if(process.argv[2]) await p.screenshot({path:process.argv[2]+'/scan-before.png'})
await p.getByLabel('문서 종류').selectOption('order')
const textarea=p.getByLabel('교정할 인식 문장')
const check=p.getByRole('checkbox').first()
const submitOrder=button('확인한 문장으로 ERP 대조')
assert.ok(await submitOrder.isDisabled())
await check.check()
await textarea.fill(order)
assert.ok(!await check.isChecked())
await check.check()
await submitOrder.click()
await p.locator('.compare-heading').filter({hasText:'불일치'}).waitFor({timeout:10000})
assert.equal(await p.locator('.compare-check').count(),2)
await p.getByText('교정문 근거 · 6행').first().click()
if(process.argv[2]) await p.screenshot({path:process.argv[2]+'/scan-review.png',fullPage:true})
await textarea.fill(order+' ')
assert.equal(await p.locator('.compare-heading').count(),0)
await submit({name:'order.png',mimeType:'image/png',buffer:png})
await submit(root('eval/formats/reports/N10.pdf'))
await p.getByLabel('문서 종류').selectOption('inspection')
await textarea.fill('품목 코드 RD-80\n문서 번호 QC-2612-810\nLOT 번호 R-2612-10\n항목 하한 상한 측정값\n백래시 - 0.85 0.81')
await check.check()
await button('확인한 문장으로 기준 비교').click()
await p.getByText(/백래시 0.81.*합격/).first().waitFor({timeout:5000})
for (const width of [390,320,1024]) {
 await p.setViewportSize({width,height:860})
 await p.waitForTimeout(250)
 assert.equal(await p.evaluate(()=>document.body.scrollWidth-innerWidth),0)
}
assert.deepEqual(errors,[])
assert.deepEqual(requests,['/agent/scan','/agent/scan/review','/agent/scan','/agent/scan','/agent/scan/review'])
console.log('Scan PDF, PNG, edit/reset/review, no mutations OK')
}finally{await b.close()}
