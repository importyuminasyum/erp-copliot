<script setup>
import { computed, ref, onMounted, onBeforeUnmount } from 'vue'
import { api, refresh, session } from '../src/api'
import LoginFields from '../src/LoginFields.vue'
import { shots, teams, faq } from './examples'
import { image } from './image'
import Shot from './Shot.vue'

const menu=ref(false), flow=ref(1), answer=ref(6), current=ref(0), zoom=ref(false)
const viewer=ref(null), dialog=ref(null)
const busy=ref(false), error=ref(''), notice=ref(''), formKey=ref(0)
const secure=window.isSecureContext
const opened=ref(false), forDownload=ref(false)
const verified=computed(()=>Boolean(session.user && session.password_verified))
const modeName=computed(()=>({local:'실습 계정 로그인',erp:'직원 로그인',showcase:'시연 계정 로그인'}[session.mode] || '로그인'))
const modeHint=computed(()=>({
  local:'이 PC에서 만든 실습 계정으로 로그인하세요. 회사 계정은 사용하지 마세요.',
  erp:'기존 ERP 계정으로 로그인하세요. 열람할 수 있는 업무와 문서는 계정 권한에 따라 달라집니다.',
  showcase:'전용 시연 ERP 계정의 아이디와 비밀번호를 입력하세요.'
}[session.mode] || ''))
function show(i) {
  current.value=i
  zoom.value=false
  menu.value=false
  if (!viewer.value.open) viewer.value.showModal()
  viewer.value.querySelector('.viewport').scrollTo(0,0)
}
function closeLogin() {
  if (busy.value) return
  dialog.value.close()
}
function resetForm() {
  opened.value=false
  formKey.value++
  error.value=''
}
function loginRoute() {
  if (location.hash === '#download') {
    history.replaceState(null,'',location.pathname+'#install')
    document.querySelector('#install').scrollIntoView()
    openLogin(true)
  } else if (location.hash === '#login') {
    history.replaceState(null,'',location.pathname)
    openLogin()
  }
}
async function check() {
  if (!secure || busy.value) return
  busy.value=true
  error.value=''
  try {
    // The server clears an expired ERP session on the first read. Retry only that read.
    await refresh().catch(e=>{
      if (e.status!==401) throw e
      session.user=null
      return refresh()
    })
  } catch {
    session.user=null
    session.mode=''
    session.roles=[]
    error.value='세션을 확인할 수 없습니다. 포털 연결을 확인하고 다시 시도하세요.'
  } finally { busy.value=false }
}
async function openLogin(download=false) {
  forDownload.value=download
  menu.value=false
  notice.value=''
  opened.value=true
  if (!dialog.value.open) dialog.value.showModal()
  await check()
  if (!verified.value) dialog.value.querySelector('input')?.focus()
}
async function download() {
  if (busy.value) return
  if (!verified.value) return openLogin(true)
  busy.value=true
  notice.value=''
  let expired=false
  try {
    const response=await fetch('/api/downloads/installer/', {
      credentials:'same-origin', cache:'no-store', redirect:'error', signal:AbortSignal.timeout(90000)
    })
    if ([401,403].includes(response.status)) {
      expired=true
      return
    }
    if (!response.ok || response.headers.get('Content-Type')!=='application/zip')
      throw new Error()
    const file=await response.blob()
    const link=document.createElement('a')
    link.href=URL.createObjectURL(file)
    link.download='ERP-Copilot.zip'
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(()=>URL.revokeObjectURL(link.href),60000)
    notice.value='다운로드를 요청했습니다. 브라우저에서 저장 위치를 확인하세요.'
  } catch {
    notice.value='설치 파일을 받지 못했습니다. 포털 연결이나 파일 배포 상태를 확인하세요.'
  } finally {
    busy.value=false
    if (expired) await openLogin(true)
    else if (dialog.value.open) dialog.value.close()
  }
}
async function login(data) {
  if (!secure || !session.mode || busy.value) return
  busy.value=true
  error.value=''
  try {
    await api('session/password/','POST',data)
    await refresh()
    if (!verified.value) throw new Error('로그인 상태를 확인할 수 없습니다.')
    if (forDownload.value) {
      busy.value=false
      dialog.value.close()
      await download()
    } else location.assign('/home')
  } catch(e) {
    error.value=e.message || '로그인 정보를 확인하세요.'
  } finally { busy.value=false }
}
async function logout() {
  if (busy.value) return
  busy.value=true
  try {
    await api('session/','DELETE')
    session.user=null
    session.password_verified=false
    notice.value='로그아웃했습니다.'
    if (dialog.value.open) dialog.value.close()
  } catch {
    notice.value='로그아웃을 확인할 수 없습니다. 연결 상태를 확인하고 다시 시도하세요.'
  } finally {
    busy.value=false
    await check()
  }
}
function sync(event) {
  if (event.persisted || (event.type==='visibilitychange' && !document.hidden)) check()
}
onMounted(()=>{
  window.addEventListener('hashchange',loginRoute)
  window.addEventListener('pageshow',sync)
  document.addEventListener('visibilitychange',sync)
  if(['#login','#download'].includes(location.hash)) loginRoute()
  else check()
})
onBeforeUnmount(()=>{
  window.removeEventListener('hashchange',loginRoute)
  window.removeEventListener('pageshow',sync)
  document.removeEventListener('visibilitychange',sync)
})
</script>

<template>

<svg style="position:absolute;width:0;height:0" xmlns="http://www.w3.org/2000/svg"><defs>
<symbol id="brand" viewBox="0 0 36 36"><path d="M18 2 34 11 18 20 2 11Z" fill="#53f3d8"/><path d="M2 16 18 25 34 16V22L18 31 2 22Z" fill="#17bcd8"/><path d="M18 25 34 16V22L18 31Z" fill="#468afe"/></symbol>
<symbol id="graph" viewBox="0 0 24 24"><rect x="8" y="2" width="8" height="6" rx="1"/><path d="M12 8v4M5 16v-4h14v4"/><rect x="1.5" y="16" width="7" height="6" rx="1"/><rect x="15.5" y="16" width="7" height="6" rx="1"/></symbol>
<symbol id="spark" viewBox="0 0 24 24"><path d="M10 4Q11 13 19 14Q11 15 10 23Q9 15 1 14Q9 13 10 4ZM19 1v8M15 5h8"/></symbol>
<symbol id="zoom" viewBox="0 0 24 24"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10h6M10 7v6"/></symbol>
</defs></svg>
<header><div class="wrap bar"><a href="#top" class="logo" @click="menu=false"><svg><use href="#brand"/></svg>ERP Copilot</a>
<nav :class="{open:menu}" @click="menu=false"><a href="#flow">업무 가시화</a><a href="#agent">AI 에이전트</a><a href="#quality">성적서 검토</a><a href="#teams">부서별 활용</a><a href="#scope">도입 안내</a><a class="phone-install" href="#install">다운로드 및 앱 설치</a></nav>
<div class="entry-actions">
  <a class="download-nav" @click="menu=false" href="#install">다운로드</a>
  <template v-if="session.user">
    <a class="install-nav" href="/home">내 업무</a>
    <button class="exit" :disabled="busy" @click="logout">로그아웃</button>
  </template>
  <button v-else class="install-nav" :disabled="busy" @click="openLogin()">로그인</button>
</div><button class="menu" aria-label="메뉴" :aria-expanded="menu" @click="menu=!menu">{{menu?'×':'☰'}}</button></div></header>
<main>
<div class="hero"><div class="wrap intro"><div class="lead">
<div class="kicker">ERPNext 연동 · 제조업 업무 지원</div>
<h1>기존 ERP 그대로,<br><em>설계 변경부터 출하까지</em></h1>
<p>2D·3D로 인계가 늦어진 문서와 담당 부서를 확인하세요.<br>AI 에이전트에 품번을 물으면 근거 문서와 전표를 찾아줍니다.</p>
<div class="actions"><a v-if="session.user" href="/home">업무 공간 열기</a><a v-else href="#login" @click.prevent="openLogin()">로그인하고 시작하기</a><a href="#flow">시연 둘러보기</a></div>
<p class="session-name" v-if="session.user">{{session.user.name}}님으로 로그인했습니다. <a href="/quality/reviews">검토 게시판</a></p>
</div><img class="art" src="./tour/hero.webp" alt="설계 도면과 생산 부품, 출하 차량을 연결한 제조 업무 개념도"></div></div>
<section id="flow" class="wrap tour">
<div class="kicker">업무 가시화</div><h2>내 업무에서 부서별 인계까지</h2>
<div class="strip" aria-label="업무 가시화 시연 화면" role="group"><button v-for="i in [0,1,2,3,4,5]" :aria-pressed="flow===i" @click="flow=i">{{shots[i][1]}}</button></div>
<div class="stage"><div aria-live="polite"><small>전용 ERP · 시연 데이터</small><h3>{{shots[flow][3]}}</h3><p>{{shots[flow][4]}}</p><button class="next" @click="flow=(flow+1)%6">다음 화면 · {{shots[(flow+1)%6][1]}}</button></div><Shot @open="show" :n="flow"></Shot></div>
</section>
<div class="tint" id="agent"><section class="wrap tour">
<div class="kicker">AI 에이전트</div><h2>품번으로 질문하고 전표로 확인하세요</h2>
<div class="strip" aria-label="AI 에이전트 시연 화면" role="group"><button v-for="i in [6,7,8,9]" :aria-pressed="answer===i" @click="answer=i">{{shots[i][1]}}</button></div>
<div class="stage"><div aria-live="polite"><small>JM-3 · 가상 설계 변경 시연</small><h3>{{shots[answer][3]}}</h3><p>{{shots[answer][4]}}</p><button class="next" @click="answer=answer===9?6:answer+1">다음 화면 · {{shots[answer===9?6:answer+1][1]}}</button></div><Shot @open="show" :n="answer"></Shot></div>
<div class="compare"><div><h3>생산 세 건의 도면과 출하 이력</h3><p>에이전트가 찾은 제조 전표의 투입 부품과 완제품 시리얼을 출하 전표와 대조합니다. 미적용 건의 출하 여부는 추가 확인이 필요합니다.</p><div class="switch"><button @click="show(10)">2D 업무 순서</button><button @click="show(11)">3D 연결 경로</button><button @click="show(12)">대화 원문</button></div></div><table><caption>가상 시연 · 고정 답변 예시</caption><thead><tr><th>생산 건</th><th>도면 적용</th><th>출하 고객</th></tr></thead><tbody><tr><td>SIM-JM-01</td><td>Rev B 적용</td><td>세종오토부품</td></tr><tr><td>SIM-JM-02</td><td class="fail">Rev A · 미적용</td><td>미확인</td></tr><tr><td>SIM-JM-03</td><td>Rev B 적용</td><td>한강정밀기계</td></tr></tbody></table></div></section></div>
<section class="wrap" id="quality"><div class="kicker">검사 성적서 검토</div><h2>원본과 대조하고, 불합격 근거까지 확인하세요</h2><p>JM-3와 별개로 구성한 가상 사례입니다. 정밀 감속기 RD-80의 재검사 성적서 QC-2412-003을 살펴보세요.</p>
<div class="cols"><article><h3>PDF 원본과 추출한 표 비교</h3><p>측정값과 단위를 대조하고 셀을 수정해 엑셀로 저장합니다. 변환은 셀 값 중심이며 스캔 문서는 인식 후 원문 확인이 필요합니다.</p><Shot @open="show" :n="13"></Shot></article><article><h3>검사 기준에 따른 판정</h3><p>기준은 두 항목 모두 1.0&nbsp;arcmin 이하입니다. <b class="fail">백래시 1.4&nbsp;arcmin은 불합격</b>, 로스트 모션 0.6&nbsp;arcmin은 합격입니다.</p><Shot @open="show" :n="14"></Shot></article></div>
<p>에이전트는 정해진 규칙으로 판정한 결과를 설명하고, 같은 LOT(R-2411-07)의 사용 이력 확인과 재검사를 안내합니다.</p></section>
<div class="tint" id="teams"><section class="wrap split"><div><div class="kicker">부서별 활용</div><h2>우리 부서에서<br>확인할 수 있는 문서는?</h2><p>회사별 업무 절차와 직원의 열람 권한에 따라 조회 범위가 달라집니다.</p></div><div><details v-for="r in teams"><summary><b>{{r[0]}}</b>{{r[1]}}</summary><p>{{r[2]}}</p></details></div></section></div>
<section class="wrap" id="scope"><div class="kicker">데이터 출처</div><h2>실측 자료와 시연 데이터를 구분합니다</h2><div class="cols"><article><h3>NIST · MTC 공개 실측 자료</h3><p>Digital Thread Box 실험의 검사 그룹 118개에 포함된 측정값 4,229건을 원본 판정 및 공차와 대조합니다. Plate와 Cover로 검색해 원본 불합격과 공차 재검토 항목을 구분할 수 있습니다. 가공 파일 60개는 개별 검사 시리얼과의 관계가 확인되지 않아 따로 집계합니다.</p><a class="source" href="https://nvlpubs.nist.gov/nistpubs/jres/124/jres.124.004.pdf" target="_blank" rel="noopener">NIST 데이터 설명 논문 보기 (PDF)</a><p>원자료 DOI · <a class="source" href="https://doi.org/10.18434/T4/1503154" target="_blank" rel="noopener">10.18434/T4/1503154</a><br>원자료 저장소에 접속할 수 없을 때는 위 논문에서 실험 방법과 데이터 구성을 확인하세요.</p></article><article><h3>가상 업무 데이터</h3><p>JM-3 설계 변경과 생산 이력, 예시 고객명과 출하 정보, RD-80 검사 성적서는 시연용입니다. 두 사례는 서로 독립적이며 NIST 실측 자료와 연결되지 않습니다.</p></article></div></section>
<div class="tint"><section class="wrap split"><div><div class="kicker">도입 안내</div><h2>지금은 ERPNext와<br>연동합니다</h2><p><strong>현재 구현</strong>　전용 시연 ERP에서 읽기 전용으로 문서 흐름과 AI 조회를 지원합니다.</p><p><strong>향후 계획</strong>　다른 ERP 연동, 인식 양식과 운영체제 확대, 실제 사용자 평가와 다중 서버 검증을 계획하고 있습니다.</p></div><div><details v-for="r in faq"><summary>{{r[0]}}</summary><p>{{r[1]}}</p></details></div></section></div>
<section id="install" class="wrap setup">
  <div class="intro-install">
    <img src="/assets/copilot-192.png" width="64" height="64" alt="">
    <div class="kicker">ERP Copilot</div><h2>내 PC에 설치하기</h2>
    <template v-if="session.installer_available">
      <p>{{verified ? '로그인한 계정으로 실습용 설치 파일을 받을 수 있습니다.' : '설치 파일을 받으려면 아이디와 비밀번호로 로그인하세요.'}}</p>
      <button type="button" class="download" :disabled="busy" @click="download">
        {{verified ? '설치 파일 다운로드' : '로그인 후 다운로드'}} <span>ZIP</span>
      </button>
      <p class="subnote">Windows · macOS · Linux<br>Python 3.11, Node.js 24, npm이 필요합니다.</p>
    </template>
    <p v-else-if="!busy">이 포털에는 배포 중인 설치 파일이 없습니다. 기존 포털을 앱으로 사용할 수 있습니다.</p>
  </div>
  <div class="setup-steps">
    <h3>설치 방법</h3>
    <ol v-if="session.installer_available">
      <li><b>다운로드한 ZIP을 풀어 주세요.</b><p>폴더 안의 README.txt에서 운영체제별 실행 방법을 확인하세요.</p></li>
      <li><b>실습용 서버를 시작하세요.</b><p>처음 실행할 때는 별도의 실습 계정을 만드세요. 회사 ERP와 연결되지 않습니다.</p></li>
    </ol>
    <div class="company"><strong>이미 포털을 사용하고 계신가요?</strong>
      <p>서버를 따로 설치할 필요 없이 이 포털을 앱으로 열 수 있습니다.</p>
      <a class="local-entry" href="/home#install">브라우저에서 앱 설치하기</a>
    </div>
  </div>
</section></main><footer><div class="wrap bar"><a class="logo" href="#top"><svg><use href="#brand"/></svg>ERP Copilot</a><a href="#top">맨 위로</a></div></footer>
<dialog @keydown.left.prevent="show((current+shots.length-1)%shots.length)" @keydown.right.prevent="show((current+1)%shots.length)" ref="viewer" aria-label="구현 화면 확대" @click.self="viewer.close()"><div class="tools"><strong>{{shots[current][1]}} · 가상 시연</strong><button @click="zoom=!zoom">{{zoom?'화면 맞춤':'원본 크기'}}</button><button aria-label="닫기" @click="viewer.close()">×</button></div><div class="viewport"><img :class="{full:zoom}" :src="image(current)" :alt="shots[current][2]"></div><div class="tools"><button @click="show((current+shots.length-1)%shots.length)">이전</button>{{current+1}} / {{shots.length}}<button @click="show((current+1)%shots.length)">다음</button></div></dialog>

<dialog ref="dialog" class="access-modal" aria-labelledby="signin-heading" @cancel.prevent="closeLogin" @close="resetForm" @click.self="closeLogin">
  <div class="auth-inner">
    <div class="auth-top">
      <span class="logo"><svg><use href="#brand"/></svg>ERP Copilot</span>
      <button type="button" class="close-login" aria-label="로그인 창 닫기" @click="closeLogin" :disabled="busy">×</button>
    </div>
    <h2 id="signin-heading">{{ forDownload ? (verified ? '설치 파일 다운로드' : '다운로드 로그인') : (verified ? '업무 공간' : modeName) }}</h2>
    <template v-if="!secure"><p>회사의 HTTPS 포털이나 이 PC의 로컬 주소를 이용하세요.</p></template>
    <template v-else-if="verified && forDownload">
      <p>로그인한 계정으로 설치 파일을 받습니다.</p>
      <button class="primary" type="button" :disabled="busy" @click="download">설치 파일 다운로드</button>
    </template>
    <template v-else-if="verified">
      <p>{{session.user.name}}님으로 로그인했습니다.</p>
      <a class="primary" href="/home">내 업무 열기</a>
      <a class="board" href="/quality/reviews">검토 게시판</a>
      <button class="exit" type="button" :disabled="busy" @click="logout">로그아웃</button>
    </template>
    <template v-else-if="session.mode==='recording'"><a class="primary" href="/home">기존 촬영 화면 열기</a></template>
    <template v-else-if="session.mode">
      <p v-if="session.user">빠른 로그인으로는 파일을 받을 수 없습니다. 인증에 성공하면 입력한 계정으로 전환됩니다.</p>
      <p v-else>{{modeHint}}</p>
      <LoginFields v-if="opened" password-only :key="formKey" :busy="busy"
                   :submit-label="forDownload ? '로그인하고 다운로드' : '로그인'" @login="login"/>
    </template>
    <div role="status" class="auth-status" v-if="busy">연결하는 중입니다…</div>
    <div role="alert" v-if="error" class="auth-error">{{error}} <button :disabled="busy" @click="check">다시 확인</button></div>
  </div>
</dialog>
<div v-if="notice" class="auth-notice" role="status">{{notice}} <button aria-label="알림 닫기" @click="notice=''">×</button></div>

</template>
