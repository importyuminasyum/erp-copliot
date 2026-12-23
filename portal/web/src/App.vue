<script setup>
import { ref, onMounted, computed, watchPostEffect, defineAsyncComponent } from 'vue'
import Icon from './Icon.vue'
import NistFlow from './NistFlow.vue'
import { useRouter } from 'vue-router'
import { api, session, refresh, isERP } from './api'

const Recording=defineAsyncComponent(()=>import('./Recording.vue'))
const recording=computed(()=>session.mode==='recording')
const menus=computed(()=>[
  ['home','내 업무','inbox'],['flow','업무 흐름','flow'],['agent','AI 에이전트','chat'],
  ...(isERP() ? [['changes','요청·승인','check']] : []),
  ['quality','품질 실측','table'],
  ...(isERP() && session.user?.can_audit ? [['audit','운영·감사','clock']] : [])
])
const tabs=[['measurements','제조 실측'],['processes','가공 기록'],['reviews','검토 게시판']]
const router=useRouter()
const menu=ref()
const allowed=computed(()=>menus.value.some(([key])=>key===router.currentRoute.value.path.split('/')[1]))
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
    if(session.user && !allowed.value) await router.replace("/home")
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
        <h2>{{session.nist_only?'NIST 공개 제조 실측 자료':'문서와 생산 이력 추적'}}</h2>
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
        <small>{{recording?'전용 시연 ERPNext · 초안 저장':session.mode==='showcase'?'전용 시연 환경 · ERP 읽기 전용':session.mode==='erp'?'ERPNext · 직원 계정':'로컬 작업 환경'}}</small>
      </div>
      <section class="login">
      <h1 v-if="recording">품질검사 등록 시연</h1>
      <h1 v-else>{{session.mode==='showcase'?'시연 계정 선택':'로그인'}}</h1>
      <p v-if="recording" class="muted">이 PC의 전용 ERPNext에 촬영용 초안과 원본을 저장합니다. 등록 요청 후 계정을 바꿔 승인하세요.</p>
      <p v-else class="muted">{{session.nist_only&&session.mode==='showcase'?'부서별 계정으로 실측 자료와 검토 기록을 확인합니다.':session.mode==='showcase'?'선택한 담당자의 ERP 권한으로 접속합니다.':isERP()?'기존 ERP 계정으로 로그인하세요.':'이 컴퓨터에 등록한 계정으로 로그인하세요.'}}</p>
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
  <Recording v-else-if="recording" :error="error" @logout="start('logout')"/>
  <template v-else>
    <header class="mast">
      <div class="brand"><i class="mark"></i>ERP Copilot</div>
      <nav ref="menu" aria-label="주 메뉴">
        <RouterLink v-for="[path,name,icon] in menus" :key="path" :class="{on:$route.path.startsWith('/'+path)}"
          :to="'/'+path"><Icon :name="icon"/>{{name}}</RouterLink>
      </nav>
      <div class="account"><Icon name="user"/><span>{{session.user.name}}</span><button :disabled="busy" @click="start('logout')">로그아웃</button></div>
    </header>
    <main class="page">
      <p v-if="error" role="alert">{{error}}</p>
      <div v-if="$route.meta.quality" class="quality-navigation">
        <h1>품질 실측</h1>
        <div class="quality-tabs" role="group" aria-label="품질 실측 메뉴">
          <RouterLink v-for="[path,name] in tabs" :key="path" :to="'/quality/'+path"
            :aria-current="$route.meta.quality===path?'page':null">{{name}}</RouterLink>
        </div>
      </div>
      <p v-if="!allowed" class="tip">현재 계정에서 사용할 수 없는 메뉴입니다. <RouterLink to="/home">내 업무로 이동</RouterLink></p>
      <NistFlow v-else-if="session.nist_only && $route.path==='/flow'"/>
      <RouterView v-else :key="$route.fullPath"/>
    </main>
  </template>
</template>
