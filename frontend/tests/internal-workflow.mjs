// 실제 ERP와 분리된 사내 빌드에서 승인 재확인, 조회 제한, 설계 증빙을 확인한다.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const flow = JSON.parse(readFileSync(new URL('../src/mock/flow_R-2411-07.json', import.meta.url)))
const [shipped, limited] = flow.outputs
limited.shipping_status = 'restricted'
flow.trace.nodes.find(n => n.id === limited.id).shipping_status = 'restricted'
const serial = 'JM3-DIRECT'
flow.trace.nodes.push({ id: 'unit:'+serial, kind: 'unit', item_code: 'JM-3', level: 1, label: serial,
  shipping_status: 'shipped', shipped: { customer: '추가 고객', delivery_note: 'DN-2', date: '2026-11-30' } },
  { id: 'customer:추가 고객', kind: 'customer', label: '추가 고객', level: 3 })
flow.trace.edges.push({ source: 'lot:' + flow.lot, target: 'unit:'+serial },
  { source: 'unit:'+serial, target: 'customer:추가 고객' })
flow.outputs.push({id: 'unit:'+serial, serial, customer: '추가 고객', delivery: 'DN-2', shipping_status: 'shipped'})
flow.engineering = [{ item:'JM-3', orders:[], files:[], production:[], state:'배포 확인', proof_state:'ready',
  latest: { number:'ECN-9', sent_at:'2026-12-02 17:00' },
  proofs: [{ order:'WO-1', started_at:'2026-11-25 12:00', applied:'ECN-1', expected:'ECN-2', status:'미적용',
    approved_at:'2026-11-20 13:00', sent_at:'2026-11-22 09:10',
    products: [shipped, limited].map(r=>({...r,item:'RA-6'})) }] }]

const request = { id:7, run_id:'test', status:'대기', kind:'lot_block', target:'Batch/'+flow.lot,
  title:'LOT 사용 중지', summary:'검토 필요', actions:[{type:'block_batch',label:'LOT 사용 중지'}],
  created_at:'2026-12-01T01:00Z', evidence:{document:{doc_no:'QC-ABC'}} }
const user = { name:'담당자', usr:'tester', teams:['품질'], roles:['Quality Manager'], can_approve:true, can_audit:false }
const empty = {items:[], more:false, limited:false, error:false}
const site = 'http://localhost:5189'
const b = await chromium.launch({channel:'chrome'})
try {
  const p = await b.newPage({viewport:{width:1280,height:860},reducedMotion:'reduce'})
  p.setDefaultTimeout(7000)
  const errors = [], versions = []
  p.on('pageerror', e => errors.push(e.message))
  await p.route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), key = req.method()+' '+url.pathname
    const send = json => route.fulfill({json})
    if (url.origin === site) {
      if (key === 'GET /' || /^GET \/assets\/[\w.-]+$/.test(key)) {
        const path = key === 'GET /' ? '/index.html' : url.pathname
        return route.fulfill({path:fileURLToPath(new URL('../dist-internal'+path,import.meta.url))})
      }
      switch (key) {
        case 'GET /api/auth/mode': return send({environment:'production',mode:'erpnext'})
        case 'POST /api/auth/login': return send({token:'fixture', user})
        case 'GET /api/auth/me': return send(user)
        case 'GET /api/agent/status': return send({})
        case 'GET /api/home/inbox': return send({scope:'personal', sections:{assignments:empty, pending:empty}})
        case 'GET /api/agent/recent': return send([])
        case 'GET /api/batches': return send([])
        case 'GET /api/change-requests/summary': return send({ pending: 1, recovery: 0, applied: 0 })
        case 'GET /api/change-requests': return send([request])
        case 'GET /api/batches/R-2411-07/flow': return send(flow)
        case 'POST /api/change-requests/7/approve': {
          versions.push(req.postDataJSON().review_version)
          if (versions.length === 1) {
            request.evidence = { ...request.evidence, checked_at:'2026-12-01T02:00Z', stock_qty:50,
              impact:{ summary:{shipped:1, customers:1}, shipments:[{serial,customer:'추가 고객',delivery_note:'DN-2'}] },
              review:{version:1, previous_qty:54, previous_at:request.created_at, before:{summary:{shipped:0,customers:0}}} }
          } else Object.assign(request,{status:'승인·반영',decided_by:user.name,decided_at:'2026-12-01T02:05Z'})
          return send(request)
        }
      }
    }
    errors.push(key)
    return route.abort()
  })
  const button = name => p.getByRole('button',{name,exact:true})
  await p.goto(site+'/#/requests?id=7')
  await p.getByLabel('ERPNext 아이디').fill(user.usr)
  await p.getByLabel('비밀번호').fill('fixture')
  await button('로그인').click()
  await button('승인하고 ERP 반영').click()
  const box = p.locator('.cr-review')
  await box.waitFor()
  assert.match(await box.innerText(), /재고 54 → 50/)
  assert.match(await box.innerText(), /추가 고객 · DN-2/)
  const confirm = button('변경 확인 후 승인하고 ERP 반영')
  assert.ok(await confirm.isDisabled())
  assert.ok(await button('거절').isEnabled())
  assert.deepEqual(versions,[0])
  await box.getByRole('checkbox').check()
  await confirm.click()
  await p.locator('.cr .decided').waitFor()
  assert.deepEqual(versions,[0,1])
  await p.goto(site+'/#/flow?lot=R-2411-07')
  await p.locator('[data-port="unit:JM3-DIRECT"]').waitFor()
  assert.match(await p.locator('.process-overview').innerText(), /출하 확인 2대 · 조회 제한 1대/)
  assert.match(await p.locator('.process-overview').innerText(), /출하 후 발견/)
  assert.match(await p.locator('[data-port="'+shipped.id+'"]').innerText(), /ECN 미적용 영향/)
  assert.doesNotMatch(await p.locator('[data-port="unit:JM3-DIRECT"]').innerText(), /ECN 미적용 영향/)
  await p.locator('[data-port="'+limited.id+'"]').click()
  await p.locator('.inspect-values').getByText(/출하 조회 제한/).waitFor()
  await button('3D 보기').click()
  await p.getByRole('group', {name:'3D 업무 흐름',exact:true}).waitFor()
  const unit = p.locator('[data-block="'+shipped.id+'"]')
  await unit.waitFor()
  assert.match(await unit.getAttribute('aria-label'), /ECN 미적용 영향/)
  await button('품번·설계 변경').click()
  const proof = p.locator('.eng-proof')
  await proof.waitFor()
  assert.match(await proof.innerText(),/생산 당시 기준 ECN-2 · 실제 적용 ECN-1/)
  assert.match(await proof.innerText(),/세종오토부품/)
  assert.match(await proof.innerText(),/출하 조회 제한/)
  await p.setViewportSize({width:390,height:850})
  assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),390)
  assert.deepEqual(errors,[])
  console.log('사내 빌드 · 재확인 전 승인 차단, 출하 2건과 조회 제한 1건 구분, 생산 당시 ECN 증빙 확인')
} finally {
  await b.close()
}
