<script setup>
import { ref,onMounted } from 'vue'
import { useRoute,useRouter } from 'vue-router'
import { api,useLoad,hasImpact,impactLink } from './api'
const route=useRoute(),router=useRouter(),{data:r,error,pending,run}=useLoad()
const id=route.params.id, title=ref(''), body=ref(''), topics=ref([]),busy=ref(false),open=ref(false)
const q=ref('판정 근거와 공차를 설명해 줘'),response=ref(null),thinking=ref(false)
async function ask(){
  thinking.value=true;response.value=null
  try {response.value=await api('measurements/'+id+'/ask/','POST',{question:q.value})}
  catch(e){response.value={text:e.message}} finally {thinking.value=false}
}
async function load() {
  await run(async()=>{
    const [row,posts]=await Promise.all([api('measurements/'+id+'/'),api('reviews/?measurement='+id)])
    topics.value=posts.results
    return row
  })
}
async function save(post=false){
  busy.value=true;error.value=''
  try {
    if (post) {
      const item=await api('reviews/','POST',{measurement:id,title:title.value,body:body.value})
      await router.push('/reviews/'+item.id)
    } else {
      await api('measurements/'+id+'/reviewed/',r.value.reviewed?'DELETE':'PUT')
      await load()
    }
  } catch(e) {error.value=e.message} finally {busy.value=false}
}
onMounted(load)
</script>

<template>
  <RouterLink :to="router.options.history.state.back?.startsWith('/quality/measurements?')?router.options.history.state.back:'/measurements'">← 검사 기록</RouterLink>
  <p v-if="error" role="alert">{{error}}</p><p v-if="pending">기록을 확인하고 있습니다…</p>
  <template v-if="r">
    <div class="heading"><div><p class="eyebrow">NIST · {{r.part}} · 그룹 {{r.group_number}} · 특성 {{r.characteristic_id}}</p><h2>{{r.characteristic_name || r.characteristic_type}}</h2></div>
      <button :class="{primary:!r.reviewed}" :disabled="busy" @click="save()">{{r.reviewed?'내 검토 완료 취소':'내 검토 완료'}}</button></div>
    <div class="card line" v-if="hasImpact(r)">
      <strong>실측 FAIL · {{r.part}}</strong>
      <span>가상 제품과 출하 고객까지 시연 경로를 확인할 수 있습니다.</span>
      <RouterLink class="button primary" :to="impactLink(r)">불합격 영향 경로 보기 →</RouterLink>
    </div>
    <div class="split">
      <div>
        <section class="card">
          <div class="line"><h2>측정 근거</h2><RouterLink v-if="hasImpact(r)" class="badge bad" :to="impactLink(r)">원본 FAIL · 영향 경로 →</RouterLink><span v-else class="badge" :class="{bad:r.characteristic_status==='FAIL',good:r.characteristic_status==='PASS'}">원본 {{r.characteristic_status}}</span></div>
          <div class="numbers">
            <div>기준값<strong>{{r.target_value||'—'}}</strong></div>
            <div>{{r.defined_as_limit==='false'?'최소 편차':'하한'}}<strong>{{r.minimum||'—'}}</strong></div>
            <div>실측값<strong>{{r.measured_value||'—'}}</strong></div>
            <div>{{r.defined_as_limit==='false'?'최대 편차':'상한'}}<strong>{{r.maximum||'—'}}</strong></div>
          </div>
          <p :class="r.needs_check?'hint':'tip'">{{r.reason}}</p>
          <dl><template v-if="r.erp_group"><dt>ERPNext</dt><dd>{{r.erp_group}}</dd></template><dt>원본 파일</dt><dd>{{r.source}}</dd><dt>그룹 판정</dt><dd>{{r.group_status}}</dd><dt>시리얼</dt><dd>{{r.serial||'미기재'}}</dd><dt>측정 식별자</dt><dd>{{r.measurement_key}}</dd></dl>
        </section>
        <section class="card">
          <h2>실측 기록에 질문하기</h2>
          <p class="muted">판정, 출처, 그룹 결과, 다음 조치를 선택한 기록에서 확인합니다.</p>
          <form class="filters" @submit.prevent="ask">
            <input aria-label="실측 질문" maxlength="240" required v-model.trim="q">
            <button class="primary" :disabled="thinking||!q">{{thinking?'확인 중…':'질문하기'}}</button>
          </form>
          <div v-if="response" class="tip" role="status">{{response.text}}
            <small>{{response.method}} · {{response.source}}</small>
          </div>
        </section>
        <section class="card">
          <div class="line"><h2>동료와 검토</h2><button @click="open=!open">{{open?'닫기':'검토 글 쓰기'}}</button></div>
          <form class="stack" v-if="open" @submit.prevent="save(true)">
            <label>제목<input v-model.trim="title" required maxlength="120"></label>
            <label>검토 내용<textarea v-model.trim="body" required maxlength="2000" placeholder="실험 기록에 관한 내용만 작성하세요."></textarea></label>
            <button class="primary" :disabled="busy||!title||!body">게시하기</button>
          </form>
          <RouterLink class="task" v-for="item in topics" :key="item.id" :to="'/reviews/'+item.id">{{item.title}} · 댓글 {{item.replies}}</RouterLink>
          <p class="muted" v-if="!topics.length&&!open">아직 등록된 검토 글이 없습니다.</p>
          <RouterLink v-if="topics.length===20" :to="'/reviews?measurement='+id">전체 글 보기</RouterLink>
        </section>
      </div>
      <aside class="card"><h2>다음에 검토할 기록</h2>
        <p class="muted">미검토 기록 중 원본 FAIL 4점, 같은 부품 2점, 같은 특성 1점을 더해 추천합니다.</p>
        <RouterLink v-for="item in r.recommendations" :key="item.id" :to="'/measurements/'+item.id" class="task">
          <div class="line"><b>{{item.part}} · {{item.group}}</b><span class="badge">{{item.score}}점</span></div>
          <strong>{{item.name}}</strong><small>{{item.why.join(' · ')}}</small><small>{{item.source}}</small>
          <span v-if="item.needs_check" class="warn">공차 확인</span>
        </RouterLink>
        <p v-if="!r.recommendations.length">추가 추천 기록이 없습니다.</p>
      </aside>
    </div>
  </template>
</template>
