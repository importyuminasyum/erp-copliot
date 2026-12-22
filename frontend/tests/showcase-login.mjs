// 두 빌드를 동일한 임시 주소에서 번갈아 제공한다. 로컬 시연 서버와 실제 ERP는 사용하지 않는다.
import assert from 'node:assert/strict'
import { createServer } from 'node:http'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const root = fileURLToPath(new URL('../',import.meta.url))
const dist = {
  internal: process.env.COPILOT_INTERNAL_DIST || resolve(root,'dist-internal'),
  showcase: process.env.COPILOT_SHOWCASE_DIST || resolve(root,'dist-showcase'),
}
const roles = [
  ['buy','구매 담당자','구매'], ['production','생산 담당자','생산'], ['lead','생산 책임자','생산'],
  ['quality','품질 등록자','품질'], ['manager','품질 승인자','품질'],
  ['design','설계 담당자','설계'], ['sales','영업 담당자','영업'],
]
const actors = new Map([...roles,['admin','사내 관리자','관리']].map(([key,name,team])=>[key,{
  token:'fixture-'+key,
  user:{usr:key==='admin' ? 'fixture-admin' : 'eta-'+key+'@example.com',name,teams:[team],roles:[],can_approve:key==='manager',can_audit:key==='admin'},
}]))
const types = {js:'text/javascript',css:'text/css',html:'text/html',svg:'image/svg+xml',woff2:'font/woff2'}
const errors = [], selections = [], logouts = []
const loggedIn = {internal:null,showcase:null}
let build='internal', mismatch=false, expire=false, failure='', pause
const server = createServer(async (req,res)=>{
  const mode = build
  const path = new URL(req.url,'http://localhost').pathname
  const route = req.method+' '+path
  const send = (json,status=200)=>{
    res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'})
    res.end(JSON.stringify(json))
  }
  try {
    if (req.method==='GET' && (path==='/' || /^\/assets\/[\w.-]+$/.test(path))) {
      const file = path==='/' ? 'index.html' : path.slice(1)
      const content = await readFile(resolve(dist[mode],file))
      res.writeHead(200,{'Content-Type':types[file.split('.').at(-1)] || 'application/octet-stream','Cache-Control':'no-store'})
      return res.end(content)
    }
    if (path==='/favicon.ico') { res.writeHead(204); return res.end() }
    const actor = loggedIn[mode]
    if (req.headers.authorization && req.headers.authorization!=='Bearer '+actor?.token) {
      errors.push('다른 화면의 로그인 상태가 전달됨')
      return send({},403)
    }
    if (route==='GET /api/auth/mode') {
      const showcase = (mode==='showcase')!==mismatch
      return send({mode:'erpnext',environment:'production',...(showcase && {showcase:true})})
    }
    if (route==='POST /api/showcase/login' || route==='POST /api/auth/login') {
      let payload=''
      for await (const chunk of req) payload+=chunk
      const body = JSON.parse(payload)
      let key='admin'
      if (route==='POST /api/showcase/login') {
        assert.equal(mode,'showcase')
        assert.equal(req.url,path)
        assert.deepEqual(Object.keys(body),['key'])
        key=body.key
        assert.ok(roles.some(([k])=>k===key))
        selections.push(key)
      } else {
        assert.deepEqual(body,{usr:'fixture-admin',pwd:'fixture'})
      }
      if (pause) await pause
      if (failure==='denied') return send({detail:'시연 계정 확인에 실패했습니다.'},401)
      if (failure==='incomplete') return send({user:{}})
      if (failure==='wrongUser') return send(actors.get('sales'))
      loggedIn[mode]=actors.get(key)
      return send(loggedIn[mode])
    }
    assert.ok(actor && req.headers.authorization,'로그인 전 업무 요청')
    switch (route) {
      case 'GET /api/auth/me':
        if (expire) {
          expire=false
          loggedIn[mode]=null
          return send({detail:'로그인 만료'},401)
        }
        return send(actor.user)
      case 'POST /api/auth/logout':
        logouts.push(actor.user.name)
        loggedIn[mode]=null
        return send({ok:true})
      case 'GET /api/agent/status': return send({})
      case 'GET /api/change-requests/summary': return send({pending:0,recovery:0,applied:0})
      case 'GET /api/agent/recent':
      case 'GET /api/change-requests':
      case 'GET /api/batches': return send([])
      case 'GET /api/home/inbox': {
        const empty={items:[],limited:false,more:false,error:false}
        return send({scope:'personal',teams:actor.user.teams,can_review:actor.user.can_approve,
          sections:{assignments:empty,pending:empty}})
      }
      default: throw new Error('예상하지 않은 요청')
    }
  } catch (e) {
    errors.push(route+' '+e.message)
    return send({},500)
  }
})

let browser
try {
  await new Promise((ok,fail)=>server.once('error',fail).listen(0,'127.0.0.1',ok))
  const origin='http://127.0.0.1:'+server.address().port
  browser=await chromium.launch({channel:'chrome'})
  const p=await browser.newPage({viewport:{width:1280,height:850},serviceWorkers:'block'})
  p.setDefaultTimeout(7000)
  p.on('pageerror',err=>errors.push(err.message))
  await p.route('**/*',route=>{
    if (new URL(route.request().url()).origin===origin) return route.continue()
    errors.push('외부 요청 차단')
    return route.abort()
  })
  const gate=p.locator('.showcase-gate')
  const buttons=gate.locator('.showcase-roles button')
  const role=name=>gate.getByRole('button',{name,exact:true})
  const storage=()=>p.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith('erp-') && k.endsWith('-session')).sort())
  const adminKey='erp-internal-session', demoKey='erp-showcase-session'
  const home=async name=>{
    await p.locator('.inbox[aria-busy=false]').waitFor()
    await p.getByRole('button',{name:name+' · 로그아웃'}).waitFor()
    assert.equal(await gate.count(),0)
    assert.match(await p.locator('.work-intro').innerText(),new RegExp(name))
  }
  const manual=async()=>{
    await p.getByLabel('ERPNext 아이디').fill('fixture-admin')
    await p.getByLabel('비밀번호').fill('fixture')
    await p.getByRole('button',{name:'로그인',exact:true}).click()
  }
  const hold=async test=>{
    let resume
    pause=new Promise(resolve=>{resume=resolve})
    try { await test() } finally { pause=undefined; resume() }
  }

  await p.goto(origin+'/#/home')
  await p.getByLabel('ERPNext 아이디').waitFor()
  assert.equal(await gate.count(),0)
  assert.doesNotMatch(await p.locator('body').innerText(),/시연 전용|어느 부서의 업무/)
  await manual()
  await home('사내 관리자')
  assert.deepEqual(await storage(),[adminKey])

  build='showcase'
  await p.reload()
  await gate.waitFor()
  assert.equal(await buttons.count(),7)
  assert.deepEqual(await buttons.evaluateAll(nodes=>nodes.map(n=>n.getAttribute('aria-label')).sort()),roles.map(r=>r[1]).sort())
  assert.equal(await p.getByLabel('비밀번호').isVisible(),false)
  for (const width of [320,390,820,1280]) {
    await p.setViewportSize({width,height:850})
    assert.deepEqual(await p.locator('html,.showcase-gate,.showcase-group,.showcase-group button').evaluateAll(nodes=>
      nodes.filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.className)),[],'로그인 화면 가로 넘침 '+width)
  }
  for (const [kind,message] of [['denied',/시연 계정 확인에 실패/],['incomplete',/계정을 확인할 수 없습니다/],['wrongUser',/계정을 확인할 수 없습니다/]]) {
    failure=kind
    await role('구매 담당자').click()
    await gate.getByRole('alert').filter({hasText:message}).waitFor()
    assert.deepEqual(await storage(),[adminKey])
    assert.equal(await gate.locator('.showcase-roles button:visible').count(),7)
    assert.equal(await gate.locator('.showcase-roles button:disabled').count(),0)
  }
  failure=''
  const start=selections.length
  for (const [key,name,team] of roles) {
    if (key==='buy') {
      await gate.locator('summary').click()
      await hold(async()=>{
        await role(name).click()
        assert.equal(await gate.locator('.showcase-roles button:disabled').count(),7)
        assert.ok(await gate.getByLabel('비밀번호').isDisabled())
      })
    } else await role(name).click()
    await home(name)
    assert.equal(new URL(p.url()).hash,'#/home')
    assert.ok((await p.locator('.work-intro').innerText()).includes(name+' · '+team))
    assert.deepEqual(await storage(),[adminKey,demoKey])
    if (key==='buy') {
      // 같은 탭에서 빌드만 바꿔 각자 로그인한 사용자로 복원되는지 확인한다.
      build='internal'
      await p.reload()
      await home('사내 관리자')
      build='showcase'
      await p.reload()
      await home(name)
    }
    await p.getByRole('button',{name:name+' · 로그아웃'}).click()
    await gate.waitFor()
    assert.deepEqual(await storage(),[adminKey])
  }
  assert.deepEqual(selections.slice(start),roles.map(r=>r[0]))
  assert.deepEqual(logouts,roles.map(r=>r[1]))

  // 직접 로그인 중 부서 버튼의 중복 진입을 막고, 만료되면 시연 선택 화면으로 복귀한다.
  await gate.locator('summary').click()
  await hold(async()=>{
    await manual()
    assert.equal(await gate.locator('.showcase-roles button:disabled').count(),7)
  })
  await home('사내 관리자')
  expire=true
  await p.reload()
  await gate.waitFor()
  assert.deepEqual(await storage(),[adminKey])
  // 잘못 연결한 서버는 양쪽 모두 로그인 전에 중단한다.
  mismatch=true
  for (const mode of ['internal','showcase']) {
    build=mode
    await p.reload()
    await p.getByRole('alert').waitFor()
    assert.equal(await gate.count(),0)
    assert.equal(await p.locator('input[type=password]').count(),0)
    assert.equal(await p.locator('.inbox').count(),0)
  }
  assert.deepEqual(errors,[])
  console.log('사내·시연 구분, 부서 7개 계정 선택·홈·로그아웃, 키 단독 전송, 동시 선택 차단, 오류와 만료 복귀, 모바일 통과')
} finally {
  await browser?.close()
  server.closeAllConnections()
  server.close()
}
