// Open the latest verified test draft with a fresh, non-persistent demo browser.
import { chromium } from 'playwright-core'
import { once } from 'node:events'

const origin='http://127.0.0.1:18348'
async function launch(check){
  for(const channel of process.platform==='win32'?['msedge','chrome']:['chrome','msedge']){
    try {return await chromium.launch({channel,headless:check})} catch { /* try the other installed browser */ }
  }
  throw Error('browser unavailable')
}

async function open(){
  const check=process.argv.includes('--check')
  let line=''
  for await(const chunk of process.stdin)line+=chunk.toString()
  const {usr,pwd,name,receipt,lot,document}=JSON.parse(line)
  if(usr!=='eta-manager@example.com'||!/^MAT-QA-[\d-]+$/.test(name)||!lot.startsWith('R-FILM-'))throw Error('target')
  const browser=await launch(check)
  try{
    const page=await browser.newPage({viewport:check?{width:1440,height:900}:null})
    const login=await page.request.post(origin+'/api/method/login',{form:{usr,pwd},maxRedirects:0})
    if(!login.ok())throw Error('login')
    const response=await page.request.get(origin+'/api/resource/Quality%20Inspection/'+name,{maxRedirects:0})
    const {data}=await response.json()
    if(data.name!==name||data.owner!==usr||data.docstatus!==0||data.reference_name!==receipt||
       data.batch_no!==lot||!data.remarks.includes(document))throw Error('draft')
    await page.goto(origin+'/desk/stock/quality-inspection/'+name,{waitUntil:'domcontentloaded'})
    const link=page.locator('a:visible').filter({hasText:document+'.pdf'}).last()
    await link.waitFor({timeout:25000})
    console.log(name,'· ERPNext에서 초안과 첨부 파일을 확인했습니다.')
    if(!check){
      console.log('Attachments에서 PDF를 여세요. 촬영 후 창을 닫으면 종료합니다.')
      await Promise.race([once(page,'close'),once(browser,'disconnected')])
    }
  }finally{await browser.close()}
}
open().catch(()=>{console.error('ERPNext 화면을 열 수 없습니다. Edge 또는 Chrome 설치, 시연 서버와 마지막 승인 결과를 확인하세요.');process.exitCode=1})
