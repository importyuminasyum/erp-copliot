<script setup>
import { ref, onMounted, computed, watchPostEffect } from 'vue'
import Icon from './Icon.vue'
import NistFlow from './NistFlow.vue'
import { useRouter } from 'vue-router'
import { api, session, refresh, isERP } from './api'

const menus=computed(()=>session.nist_only?
  [['measurements','제조 실측'],['processes','가공 기록'],['reviews','검토 게시판'],['agent','AI 에이전트']]:
  [['home','내 업무'],['flow','업무 흐름'],['agent','AI 에이전트'],['changes','변경 요청'],['measurements','제조 실측'],['reviews','검토 게시판'],['audit','운영 및 감사']]
  .filter(([path])=>path==='audit'?session.user?.can_audit:(path!=='changes'||isERP())))
const router=useRouter()
const menu=ref()
const icons={home:'inbox',flow:'flow',agent:'chat',changes:'check',measurements:'table',reviews:'document',audit:'clock'}
watchPostEffect(()=>{
  const path=router.currentRoute.value.path
  if(!path||!session.user||!menu.value)return
  const active=menu.value.querySelector('a.on')
  if(active&&menu.value.scrollWidth>menu.value.clientWidth)
    menu.value.scrollLeft=active.offsetLeft-menu.value.offsetLeft-(menu.value.clientWidth-active.offsetWidth)/2
})
const error=ref(''), busy=ref(false), username=ref(''), password=ref('')
async function start(action, key) {
  if (busy.value) return
  busy.value=true
  error.value=''
  try {
    if (action==='login') await api('session/','POST',key ? {key} : {username:username.value,password:password.value})
    if (action==='logout') {
      await api('session/','DELETE')
      session.user=null
      await router.replace('/home')
    }
    await refresh()
  } catch(e) {error.value=e.message}
  finally {busy.value=false;password.value=''}
}
onMounted(()=>start())
</script>

<template>
  <main v-if="!session.user" class="welcome">
    <div class="access" :class="{showcase:session.roles.length}">
      <div class="identity">
        <div class="brand"><i class="mark"></i> ERP Copilot</div>
        <h2>{{session.nist_only?'제조 실측 검토':'문서와 생산 이력 추적'}}</h2>
        <p>{{session.nist_only?'검사 데이터를 비교하고 동료와 검토 결과를 공유합니다.':'부서별 문서 진행 상황과 제품 이력을 확인하고, 에이전트에 관련 자료를 물어보세요.'}}</p>
        <svg viewBox="0 0 320 180" class="blueprint" aria-hidden="true">
          <g stroke="#53728b" fill="none"><path d="m0 89 160 80 160-80M2 45l158 79 158-79M160 0v180" stroke-dasharray="4 5"/>
          <path d="M25 104V78l68-34 67 34v26l-67 34zM25 78l68 34 67-34m-67 34v26M160 78l67-34 68 34v26l-68 34-67-34m0-26 67 34 68-34m-68 34v26"/></g>
          <path d="M93 79l67-34 67 34" stroke="#78dbca" fill="none" stroke-width="2"/>
          <g v-for="(x,i) in [93,160,227]" :key="x" :transform="'translate('+x+' '+(i===1?45:79)+')'">
            <path d="M-18 0v-18l18-9 18 9V0L0 9Z" :fill="i===1?'#19ad98':'#4e88cb'"/>
            <path d="M-18-18 0-27l18 9-18 9Z" fill="white" opacity=".42"/>
            <path d="M0-9v18L18 0v-18Z" fill="#11325c" opacity=".32"/>
          </g>
        </svg>
        <small>{{session.mode==='showcase'?'전용 시연 환경 · ERP 읽기 전용':session.mode==='erp'?'ERPNext · 직원 계정':'로컬 작업 환경'}}</small>
      </div>
      <section class="login">
      <h1>{{session.mode==='showcase'?'시연 계정 선택':'로그인'}}</h1>
      <p class="muted">{{session.nist_only&&session.mode==='showcase'?'부서별 계정으로 실측 자료와 검토 기록을 확인합니다.':session.mode==='showcase'?'선택한 담당자의 ERP 권한으로 접속합니다.':isERP()?'기존 ERP 계정으로 로그인하세요.':'이 컴퓨터에 등록한 계정으로 로그인하세요.'}}</p>
      <div v-if="session.roles.length" class="roles">
        <button v-for="r in session.roles" :key="r.key" :disabled="busy" @click="start('login',r.key)">
          <strong>{{r.name}}</strong><small>{{r.detail}}</small><Icon name="right"/>
        </button>
      </div>
      <form v-else-if="session.mode" class="stack" @submit.prevent="start('login')">
        <label>아이디<input v-model="username" autocomplete="username" required></label>
        <label>비밀번호<input v-model="password" type="password" autocomplete="current-password" required></label>
        <button class="primary" :disabled="busy">로그인</button>
      </form>
      <p v-if="busy" role="status">연결하는 중입니다…</p>
      <p v-if="error" role="alert">{{error}} <button @click="start()">다시 확인</button></p>
      </section>
    </div>
  </main>
  <template v-else>
    <header class="mast">
      <div class="brand"><i class="mark"></i>ERP Copilot</div>
      <nav ref="menu" aria-label="주 메뉴">
        <template v-if="session.nist_only">
          <RouterLink :class="{on:['/home','/flow'].includes($route.path)&&$route.query.view!=='3d'}" to="/flow">전체 흐름</RouterLink>
          <RouterLink :class="{on:$route.path==='/flow'&&$route.query.view==='3d'}" to="/flow?view=3d">3D 흐름</RouterLink>
        </template>
        <RouterLink v-for="[path,name] in menus" :key="path" :class="{on:$route.path.startsWith('/'+path),secondary:path==='measurements'&&!session.nist_only}" :to="'/'+path"><Icon v-if="icons[path]" :name="icons[path]"/>{{name}}</RouterLink>
      </nav>
      <div class="account"><Icon name="user"/><span>{{session.user.name}}</span><button :disabled="busy" @click="start('logout')">로그아웃</button></div>
    </header>
    <main class="page">
      <p v-if="error" role="alert">{{error}}</p>
      <NistFlow v-if="session.nist_only && ['/home','/flow','/changes','/audit'].includes($route.path)"/>
      <RouterView v-else :key="$route.fullPath"/>
    </main>
  </template>
</template>
