<script setup>
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { api, useLoad } from './api'
const route=useRoute(), id=route.params.id, body=ref(''),parent=ref(null),busy=ref(false)
const {data,error,pending,run}=useLoad()
const path='reviews/'+(id?id+'/':'?'+new URLSearchParams(route.query))
const page=Number(route.query.page||1)
const load=()=>run(()=>api(path))
async function save(close=false) {
  busy.value=true
  try {
    if(close) await api(path,'PATCH',{resolved:!data.value.resolved})
    else await api(path+'comments/','POST',{parent:parent.value?.id||null,body:body.value})
    body.value='';parent.value=null
    await load()
  } catch(e){error.value=e.message} finally{busy.value=false}
}
onMounted(load)
</script>

<template>
  <div class="heading"><h2>검토 게시판</h2>
    <RouterLink v-if="id" to="/reviews">전체 글</RouterLink>
    <RouterLink v-else-if="data?.count" to="/measurements">검사 기록에서 글 쓰기 →</RouterLink></div>
  <p v-if="error" role="alert">{{error}}</p><p v-if="pending">불러오는 중…</p>
  <section v-if="data&&!id" class="card">
    <div class="line"><h2>검토 글 {{data.count}}건</h2><RouterLink :to="route.query.open?'/reviews':'/reviews?open=1'">{{route.query.open?'전체 보기':'미해결만 보기'}}</RouterLink></div>
    <div v-if="!data.count" class="board-empty"><span>검사 기록을 선택하면 동료에게 검토를 요청할 수 있습니다.</span>
      <RouterLink class="button primary" to="/measurements">검사 기록에서 글 쓰기</RouterLink>
    </div>
    <RouterLink v-for="post in data.results" :key="post.id" class="task" :to="'/reviews/'+post.id">
      <div class="line"><span>{{post.part}} · {{post.characteristic}}</span><span class="badge">{{post.resolved?'해결':'검토 중'}}</span></div>
      <strong>{{post.title}}</strong><small>{{post.byline}} · 댓글 {{post.replies}}</small>
    </RouterLink>
    <div v-if="data.previous||data.next" class="pager"><RouterLink v-if="data.previous" :to="{query:{...route.query,page:page-1}}">이전</RouterLink>
      <RouterLink v-if="data.next" :to="{query:{...route.query,page:page+1}}">다음</RouterLink></div>
  </section>
  <section v-if="data&&id" class="card">
    <div class="line"><RouterLink :to="'/measurements/'+data.measurement">{{data.part}} · {{data.characteristic}} 원문 →</RouterLink>
      <button v-if="data.mine" :disabled="busy" @click="save(true)">{{data.resolved?'다시 열기':'해결로 표시'}}</button></div>
    <h2>{{data.title}}</h2><small>{{data.byline}} · {{data.resolved?'해결':'검토 중'}} · {{new Date(data.created).toLocaleDateString('ko')}}</small><p class="preserve">{{data.body}}</p>
    <div class="task" v-for="comment in data.comments.filter(x=>!x.parent)" :key="comment.id">
      <div class="line"><b>{{comment.byline}}</b><button @click="parent=comment">답글</button></div><p class="preserve">{{comment.body}}</p>
      <div class="tip" v-for="sub in data.comments.filter(x=>x.parent===comment.id)" :key="sub.id"><b>{{sub.byline}}</b><p class="preserve">{{sub.body}}</p></div>
    </div>
    <form class="stack" @submit.prevent="save()">
      <div v-if="parent">{{parent.byline}}님에게 답글 <button type="button" @click="parent=null">취소</button></div>
      <label>댓글<textarea required maxlength="2000" v-model.trim="body" placeholder="검사 기록에 대한 의견을 적어 주세요."></textarea></label>
      <button class="primary" :disabled="busy||!body">{{parent?'답글 등록':'댓글 등록'}}</button>
    </form>
  </section>
</template>

<style scoped>.board-empty{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;border-top:1px solid var(--line);padding-top:16px;color:var(--grey)}</style>
