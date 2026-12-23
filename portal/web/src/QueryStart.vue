<script setup>
import {ref} from 'vue'
import {isERP,session} from './api'
import Icon from './Icon.vue'

defineProps({disabled:Boolean})
defineEmits(['ask','convert'])
const selected=ref(0)
const demo=session.mode==='showcase'
const groups=session.nist_only?[
  ['실측 조회',['전체 측정 결과','원본 FAIL','공차 검토 대상','Plate 초도 검사','가공 파일 집계']]
]:isERP()?[
  ['주요 조회',['ERP BOM 목록','오늘 할 일','최근 작업 도면','최근 발주서 3건','창고별 재고','전체 업무 흐름',...(demo?['재검사·출하 보류 요청','SIM-CASE-01 제품 이력']:[])]],
  ['설계·구매',['설계팀 자료 리스트','도면 리스트','도면 출도 했나?','ERP BOM 목록','미입고 발주서','이번 달 입고 내역']],
  ['생산·품질',['생산일 기준 최근 5건','미처리 작업 지시서','불합격 검사 내역','최근 LOT 목록','시리얼 목록','창고별 재고']],
  ['영업·인계',['출하일 기준 최근 5건','최근 납품한 제품 품번','출하 미확인 제품 진행 상황','인계받은 업무','미처리 문서','기한이 지난 업무']],
  ['업무 관리',['부서별 지연 현황','변경 요청 현황','발주서 대조 방법',...(session.nist_erp?['NIST 실측 불합격 현황']:[]),...(demo?['JM-3 최신 도면 적용 여부','JM-3가 들어간 완제품 출하 고객']:[])]]
]:[['사용 안내',['발주서 대조 방법','승인 절차','성적서 검사 방법']]]
</script>

<template>
  <div class="intro">
    <section class="queries" aria-label="업무별 질문">
      <h2>질문 예시</h2>
      <div class="categories" role="group" aria-label="질문 분류">
        <button v-for="([label],i) in groups" :key="label" :aria-pressed="i===selected" @click="selected=i">{{label}}</button>
      </div>
      <div class="prompts">
        <button v-for="q in groups[selected][1]" :key="q" :disabled="disabled" @click="$emit('ask',q)">
          {{q}}<Icon name="arrow"/>
        </button>
      </div>
    </section>
    <section class="shortcuts">
      <h2>바로 실행</h2>
      <button :disabled="disabled" @click="$emit('convert')"><Icon name="table"/>PDF ↔ 엑셀 변환<Icon name="right"/></button>
      <template v-if="isERP()">
        <button :disabled="disabled" @click="$emit('ask','부서별 지연 현황')"><Icon name="clock"/>승인·인계 지연 조회<Icon name="right"/></button>
        <button :disabled="disabled" @click="$emit('ask',demo?'JM-3 ECR부터 출하 고객까지':'최근 작업 도면')">
          <Icon name="flow"/>{{demo?'JM-3 설계 변경부터 출하까지':'최근 작업 도면'}}<Icon name="right"/>
        </button>
        <RouterLink v-if="demo" to="/measurements?characteristic_status=FAIL"><Icon name="check"/>불합격 항목 선택 후 재검사·출하 보류 요청<Icon name="right"/></RouterLink>
      </template>
      <RouterLink v-else to="/measurements"><Icon name="search"/>제조 실측 검색<Icon name="right"/></RouterLink>
    </section>
  </div>
</template>

<style scoped>
.intro{display:grid;grid-template-columns:minmax(0,2.15fr) minmax(260px,1fr);gap:30px;margin:2px 0 0}
.queries h2,.shortcuts h2{font-size:17px;font-weight:700;margin:0}
.queries h2{padding-top:10px}
.shortcuts{background:#f5f7fb;padding:0 16px 10px;border-radius:6px;align-self:start}
.shortcuts h2{border:none}
.categories,.shortcuts h2{display:flex;min-height:47px;align-items:stretch;margin:0;border-bottom:1px solid #acbac6;gap:clamp(12px,1.8vw,28px);flex-wrap:wrap}
.shortcuts h2{align-items:center;font-size:16px}
.intro button,.shortcuts a{font-size:15px;font-weight:510;text-align:left;border:0;background:none;border-radius:0;padding:0;line-height:1.45;color:#1a3247}
.categories button{font-weight:550;color:#546577;position:relative;font-size:14px}
.categories button[aria-pressed=true]{color:var(--selection);font-weight:710}
.categories button[aria-pressed=true]:after{content:"";position:absolute;bottom:-1px;width:100%;height:3px;background:var(--teal)}
.prompts{display:grid;grid-template-columns:1fr 1fr;column-gap:26px}
.prompts button,.shortcuts button,.shortcuts a{width:100%;min-height:49px;display:flex;gap:11px;align-items:center;justify-content:start;border-bottom:1px solid var(--line);padding:8px 4px}
.prompts button{min-height:49px}
.shortcuts svg:first-child{color:var(--teal)}
.intro svg:last-child{margin-left:auto;color:#6d8090;width:16px}
.intro :is(button,a):hover{color:var(--link);background:#eff5ff;text-decoration:none}
@container(max-width:900px){.intro{grid-template-columns:1fr;gap:20px}.categories{gap:0 18px}}
@container(max-width:570px){
  .intro{margin-top:4px}.categories{gap:0 6px;justify-content:space-between;margin-bottom:4px}
  .categories button{font-size:13px;min-height:40px;letter-spacing:-.35px}
  .prompts{column-gap:14px}.prompts button{font-size:14px;min-height:50px;gap:2px}
}
@container(max-width:295px){
 .categories{justify-content:start;gap:0 16px}
 .prompts{grid-template-columns:1fr}
}
</style>
