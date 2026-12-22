// 격리 ERP 시연 전용 로컬 미리보기. 사내 배포에서는 이 프로세스를 실행하지 않는다.
import {preview} from 'vite'
import {readFileSync, statSync, realpathSync, lstatSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {resolve, sep} from 'node:path'

const root = fileURLToPath(new URL('./', import.meta.url))
const profiles = JSON.parse(readFileSync(new URL('./showcase-profiles.json', import.meta.url)))
const api = 'http://127.0.0.1:18249'
const port = 18250
const host = '127.0.0.1'
const origin = 'http://' + host + ':' + port
const allowed = profiles.flatMap(group => group.roles.map(role => role.key))

function readAccounts(path) {
  if (!path || lstatSync(path).isSymbolicLink()) throw Error('외부 시연 계정 파일 경로를 지정하세요.')
  const file = realpathSync(path)
  const stat = statSync(file)
  if (!stat.isFile() || file.startsWith(realpathSync(resolve(root,'..'))+sep) ||
      (process.getuid && (stat.uid !== process.getuid() || stat.mode & 0o077))) {
    throw Error('저장소 밖의 개인 전용 계정 파일을 사용하세요.')
  }
  const data = JSON.parse(readFileSync(file,'utf8'))
  if (Object.keys(data).length !== allowed.length || !allowed.every(k=>typeof data[k]==='string' && data[k].length>0)) {
    throw Error('시연용 계정 구성을 확인하세요.')
  }
  return new Map(allowed.map(k=>[k,data[k]]))
}

const accounts = readAccounts(process.argv[2])
async function checkShowcase() {
  const config = await fetch(api+'/auth/mode',{redirect:'error',signal:AbortSignal.timeout(3000)}).then(r=>r.json())
  if (config.environment !== 'production' || config.mode !== 'erpnext' || config.showcase !== true) {
    throw Error('전용 시연 ERP에 연결된 로컬 API를 먼저 실행하세요.')
  }
}
await checkShowcase()

async function select(req,res) {
  const send = (status,data) => {
    res.writeHead(status,{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'})
    res.end(JSON.stringify(data))
  }
  if (req.method !== 'POST' || req.socket.remoteAddress !== host || req.headers.host !== host+':'+port ||
      req.headers.origin !== origin || req.headers['x-copilot-environment'] !== 'production' ||
      req.headers['content-type'] !== 'application/json') {
    return send(403,{detail:'로컬 시연 화면에서만 사용할 수 있습니다.'})
  }
  let key
  try {
    let raw=''
    for await (const chunk of req) {
      if (raw.length + chunk.length > 128) return send(400,{detail:'시연 계정 한 개를 선택하세요.'})
      raw+=chunk
    }
    const body=JSON.parse(raw)
    if (Object.keys(body).length===1) key=body.key
  } catch { /* 잘못된 선택은 로그인 전에 종료 */ }
  if (!accounts.has(key)) return send(400,{detail:'시연 계정을 선택하세요.'})
  try {
    await checkShowcase()
    // 기존 ERP 로그인 경로에서 계정, 활성 상태와 역할을 확인하고 세션을 새로 만든다.
    const result=await fetch(api+'/auth/login',{
      method:'POST',redirect:'error',signal:AbortSignal.timeout(20000),
      headers:{'Content-Type':'application/json','X-Copilot-Environment':'production'},
      body:JSON.stringify({usr:'eta-'+key+'@example.com',pwd:accounts.get(key)})
    })
    if (!result.ok) return send(403,{detail:'시연 계정의 로그인 상태와 부서 권한을 확인하세요.'})
    const {token,user}=await result.json()
    if (!token || user?.usr !== 'eta-'+key+'@example.com') throw Error()
    send(200,{token,user})
  } catch {
    send(502,{detail:'시연 ERP에 연결할 수 없습니다. 잠시 후 다시 시도하세요.'})
  }
}

const server=await preview({
  configFile:false,envFile:false,root,mode:'showcase',publicDir:false,
  build:{outDir:'dist-showcase'},
  plugins:[{
    name:'local-erp-showcase',
    configurePreviewServer(server) {
      server.middlewares.use((req,res,next)=>{
        if(req.url==='/api/showcase/login') return void select(req,res)
        next()
      })
    },
  }],
  preview:{host,port,strictPort:true,cors:false,headers:{'Cache-Control':'no-store'},
    proxy:{'^/api/':{target:api,rewrite:path=>path.slice(4)}}},
})
server.printUrls()
