<script setup>
import { ref, onMounted, computed } from 'vue'
import NistFlow from './NistFlow.vue'
import { useRouter } from 'vue-router'
import { api, session, refresh, isERP } from './api'

const menus=computed(()=>session.nist_only?
  [['measurements','제조 실측'],['processes','가공 기록'],['reviews','검토 게시판'],['agent','AI 에이전트']]:
  [['home','내 업무'],['flow','업무 흐름'],['measurements','제조 실측'],['reviews','검토 게시판'],['agent','AI 에이전트'],['changes','변경 요청'],['audit','운영 및 감사']]
  .filter(([path])=>path==='audit'?session.user?.can_audit:(path!=='changes'||isERP())))
const router=useRouter()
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
    <section class="login">
      <div class="brand"><i class="mark"></i> ERP Copilot</div>
      <p class="eyebrow">{{session.nist_only?'NIST · 제조 실측':session.mode==='showcase'?'부서별 시연 · 읽기 전용':'직원 업무 공간'}}</p>
      <h1>{{session.mode==='showcase'?'어떤 업무를 살펴볼까요?':'로그인'}}</h1>
      <p class="muted">{{session.nist_only&&session.mode==='showcase'?'계정을 선택하면 NIST 실측 자료와 개인별 검토 기록이 열립니다.':session.mode==='showcase'?'담당자를 선택하면 시연 ERP에서 허용한 업무와 문서가 열립니다.':isERP()?'기존 ERP 계정으로 로그인하세요.':'로컬 계정으로 NIST 실측 자료와 검토 게시판을 이용하세요.'}}</p>
      <div v-if="session.roles.length" class="roles">
        <button v-for="r in session.roles" :key="r.key" :disabled="busy" @click="start('login',r.key)">
          <strong>{{r.name}}</strong><small v-if="r.detail">{{r.detail}}</small>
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
  </main>
  <template v-else>
    <header class="mast">
      <div class="brand"><i class="mark"></i>ERP Copilot</div>
      <nav aria-label="주 메뉴">
        <template v-if="session.nist_only">
          <RouterLink :class="{on:['/home','/flow'].includes($route.path)&&$route.query.view!=='3d'}" to="/flow">전체 흐름</RouterLink>
          <RouterLink :class="{on:$route.path==='/flow'&&$route.query.view==='3d'}" to="/flow?view=3d">3D 흐름</RouterLink>
        </template>
        <RouterLink v-for="[path,name] in menus" :key="path" :class="{on:$route.path.startsWith('/'+path)}" :to="'/'+path">{{name}}</RouterLink>
      </nav>
      <div class="account"><span>{{session.user.name}}</span><button :disabled="busy" @click="start('logout')">로그아웃</button></div>
    </header>
    <main class="page">
      <p v-if="error" role="alert">{{error}}</p>
      <NistFlow v-if="session.nist_only && ['/home','/flow','/changes','/audit'].includes($route.path)"/>
      <RouterView v-else :key="$route.fullPath"/>
    </main>
  </template>
</template>
