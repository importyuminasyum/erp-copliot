<script setup>
import {computed} from 'vue'
import {projector,home} from '../../../frontend/src/spaceProjection.ts'
import {center} from '../../../frontend/src/spaceModel.ts'

const props=defineProps({model:Object,visible:Function})
defineEmits(['pick'])
// Use one camera scale for all departments, including when only one is selected.
const camera=projector(home,220,270,[])
const columns=computed(()=>props.model.zones.map(zone=>{
  const origin=center(zone.key)
  const blocks=zone.blocks.filter(props.visible)
  const at=(x,y,side,height)=>camera.box(origin,side/camera.scale,height/camera.scale,{x,y})
  const rows=blocks.map((block,i)=>{
    const y=52+i*46
    const color=block.status==='issue'?'#ae3642':block.status==='attention'?'#965300':'#206b81'
    const {progress}=block.row
    const state=progress.approval_late?'승인 지연':progress.handoff_late?'인계 지연':progress.action||block.row.status
    const status=progress.days>0?state+' · '+progress.days+'일 경과':block.row.status
    const label=block.locked?'목록만 · '+status:status
    return {block,y,color,label,cube:at(25,y,21,21)}
  })
  return {...zone,rows,base:at(25,rows.length*46+28,33,5)}
}).filter(zone=>zone.rows.length))
</script>
<template>
  <div class="world shelves" aria-label="부서별 3D 문서 현황">
    <p v-if="!columns.length" role="status">표시할 문서가 없습니다. 검색어나 영역을 변경하세요.</p>
    <svg v-for="zone in columns" :key="zone.key" :viewBox="'0 0 224 '+(zone.rows.length*46+60)" :aria-label="zone.title+' 문서'">
      <text x="10" y="19" fill="#1c3956" font-size="16" font-weight="700">{{zone.title}}</text>
      <text x="211" y="19" fill="#495e76" text-anchor="end" font-size="13">{{zone.rows.length}}건</text>
      <path d="M10 27H214" stroke="#c7d6e4"/>
      <g :fill="zone.color" :stroke="zone.color" fill-opacity=".14" stroke-opacity=".6">
        <polygon :points="zone.base.left"/><polygon :points="zone.base.right"/><polygon :points="zone.base.top"/>
      </g>
      <path :d="'M25 55V'+(zone.rows.length*46+24)" stroke="#506b81" stroke-dasharray="3 3"/>
      <g v-for="{block,y,color,label,cube} in zone.rows" :key="block.id" :data-node="block.id"
        :role="block.locked?'img':'button'" :aria-disabled="block.locked" :tabindex="block.locked?null:0"
        :aria-label="block.title+' · '+label+(block.locked?' · 목록만':'')"
        @click="!block.locked&&$emit('pick',block)" @keydown.enter="!block.locked&&$emit('pick',block)"
        @keydown.space.prevent="!block.locked&&$emit('pick',block)">
        <title>{{block.title}} · {{label}} · {{block.locked?'목록만':'문서 흐름 열기'}}</title>
        <rect x="3" :y="y-22" width="218" height="44" rx="5" fill="transparent"/>
        <g :fill="color"><polygon :points="cube.left" opacity=".85"/><polygon :points="cube.right" opacity=".6"/><polygon :points="cube.top"/></g>
        <text x="47" :y="y-2" fill="#1d354a" :font-size="block.title.length>17?13:14" font-weight="650">{{block.title.length>20?block.title.slice(0,19)+'…':block.title}}</text>
        <text x="47" :y="y+15" :fill="color" font-size="13">{{label.length>15?label.slice(0,14)+'…':label}}</text>
      </g>
    </svg>
  </div>
</template>
<style scoped>
.shelves{display:grid;align-items:start;grid-template-columns:repeat(auto-fit,minmax(min(100%,216px),1fr));padding:12px;gap:6px;cursor:auto;touch-action:auto;background:#f5f8fc}
.shelves svg{width:100%;max-width:296px;background:white;border:1px solid #dae3ef;border-radius:6px;justify-self:center;overflow:visible}
.shelves p{color:var(--grey);padding:15px}
.shelves g[role=button]:is(:hover,:focus-visible) rect{fill:#e8f0fc;stroke:#6187ae}
@media(max-width:600px){.shelves{grid-template-columns:1fr}.shelves svg{max-width:335px}}
</style>
