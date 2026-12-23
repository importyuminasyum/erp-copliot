<script setup>
import {link} from './api'
import Icon from './Icon.vue'

defineProps({result:Object,disabled:Boolean,latest:Boolean})
defineEmits(['ask'])
</script>

<template>
  <section class="erp-results" aria-label="ERP 조회 결과">
    <small v-if="result.query_total||!result.bom_list">{{result.query_filters.join('  ·  ')}}</small>
    <table v-if="result.bom_list&&result.catalog.length" class="design-list">
      <thead><tr><th>BOM 번호</th><th>품번</th><th>상태</th><th>수정일</th><th>상세</th></tr></thead>
      <tbody>
        <tr v-for="r in result.catalog" :key="r.document" class="bom">
          <td><RouterLink :aria-label="r.title+' 업무 흐름'" :to="{path:'/flow',query:{productSearch:r.item,productId:r.item,dataset:'erp',documentId:r.document}}">{{r.title}} <Icon name="flow"/></RouterLink></td>
          <td>{{r.item}}</td><td>{{r.status}}</td><td class="date">{{r.date||'미확인'}}</td>
          <td><button :disabled="disabled" @click="$emit('ask','BOM','',r.item)">구성 보기</button></td>
        </tr>
      </tbody>
    </table>
    <table v-else-if="result.erp_rows?.length">
      <thead><tr><th>번호</th><th>상세 내용</th><th>{{result.date_label}}</th><th>상태 · 다음 업무</th><th>연결</th></tr></thead>
      <tbody>
        <tr v-for="r in result.erp_rows" :key="r.number" class="erp-record">
          <td><b>{{r.stock?r.item:r.number}}</b><small v-if="r.stock">ERP {{r.number}}</small></td>
          <td>{{r.detail||'—'}}</td>
          <td class="date"><span>{{result.date_label}} </span>{{r.date||'미확인'}}<small v-if="r.due">기한 {{r.due}}</small></td>
          <td><b class="badge" :class="{warning:r.days,bad:r.status==='불합격'}">{{r.status||'확인 불가'}} {{r.days?' · '+r.days+'일 경과':''}}</b><small v-if="r.action">{{r.action}}</small></td>
          <td>
            <small v-if="r.locked">목록만</small>
            <RouterLink v-else-if="r.team" :to="link(r)">업무 흐름 →</RouterLink>
            <RouterLink v-else-if="r.item" :to="{path:'/flow',query:{productSearch:r.item,productId:r.item,dataset:'erp',documentId:r.document}}">제품 이력 →</RouterLink>
            <span v-else>—</span>
          </td>
        </tr>
      </tbody>
    </table>
    <button v-if="result.query_more && latest" class="next" :disabled="disabled" @click="$emit('ask','다음 페이지')">다음 {{result.query_more}}건 보기<Icon name="right"/></button>
  </section>
</template>
<style scoped>
.erp-results{container-type:inline-size;margin:4px 0 10px}
.erp-results>small{margin-bottom:10px}
table{table-layout:fixed;white-space:normal;font-size:15px}
th,td{padding:10px 12px;line-height:1.45;overflow-wrap:anywhere}
th{background:#eef2f5;color:#435462;font-weight:600;border-top:1px solid #bdcad4;font-size:13px}
th:first-child{width:24%}th:last-child{width:112px}
th:nth-child(3),.design-list th:nth-child(4){width:145px}
th:last-child,td:last-child{text-align:right}
td b{font-weight:600}td small{font-size:13px}
td button{font-size:13px;min-height:31px;padding:5px 10px}
td svg{height:15px}
.date{white-space:nowrap}.date span{display:none}
.next{margin-top:12px;float:none}
@container(max-width:760px){
  table,tbody{display:block}thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  tr{display:grid;grid-template-columns:1fr auto;gap:5px 12px;align-items:center;padding:12px 0;border-top:1px solid var(--line)}
  td,td:last-child{padding:0;border:0;text-align:left;font-size:14px}
  td:first-child{font-size:15px}.erp-record td:nth-child(2){grid-column:1/-1}
  td:last-child{grid-area:1/2;text-align:right}.date span{display:inline}.date{white-space:normal;color:var(--grey)}
  .erp-record td:nth-child(4){text-align:right}.bom td:nth-child(3){text-align:right}.bom .date{grid-column:1/-1}
  .bom .date:before{content:"수정일 "}.date small{font-size:13px}
}
</style>
