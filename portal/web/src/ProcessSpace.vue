<script setup>
import {computed} from 'vue'
import {projector,home} from '../../../frontend/src/spaceProjection.ts'
const props=defineProps({steps:Array,model:Object,visible:Function,active:String,marks:Array})
defineEmits(['pick'])
const camera=projector(home,180,216,[])
const blocks=computed(()=>new Map(props.model.zones.flatMap(z=>z.blocks).map(b=>[b.id,b])))
const stages=computed(()=>props.steps.map((step,i)=>{
  const node=blocks.value.get(step.id)
  const box=(y,side,height)=>camera.box(node,side/camera.scale,height/camera.scale,{x:90,y})
  return {node,step,x:i*180,base:box(125,83,8),cube:box(99,38,38),
    color:step.confirmed?'#126357':step.state==='attention'?'#a42637':'#894800'}
}))
</script>
<template>
  <div class="scroll"><svg class="world sequence" :style="{minWidth:(steps.length*170)+'px'}" :viewBox="'0 0 '+(180*steps.length)+' 216'" aria-label="문서 처리 순서">
    <g v-for="{x,node,step,base,cube,color} in stages" :key="step.id" :transform="'translate('+x+',0)'"
      :opacity="visible(node)?1:.28" :aria-label="step.label+' · '+step.status+' '+(step.number||'')" :aria-pressed="active===step.id"
      :data-node="step.id" role="button" tabindex="0" @click="$emit('pick',node)"
      @keydown.enter="$emit('pick',node)" @keydown.space.prevent="$emit('pick',node)">
      <title>{{step.label}} · {{step.number}} · {{step.status}}</title>
      <rect x="5" y="7" width="170" height="201" rx="7" :fill="step.id===active?'#e6e8fc':'transparent'"
        :stroke="marks?.includes(step.id)?'#ffcd70':step.id===active?'#6155b2':'transparent'" stroke-width="2"/>
      <g text-anchor="middle" font-weight="600">
        <text x="90" y="32" fill="#193958" :font-size="step.label.length>10?14:16">{{Number(step.id)+1}} · {{step.label}}</text>
        <text x="90" y="55" :fill="color" font-size="15">{{step.status}}</text>
        <text x="90" y="189" fill="#213346" :font-size="step.number?.length>15?13:15">{{step.number?.length>19?step.number.slice(0,17)+'…':step.number}}</text>
      </g>
      <g :fill="color" :stroke="color" fill-opacity=".15" stroke-opacity=".7">
        <polygon :points="base.left"/><polygon :points="base.right"/><polygon :points="base.top"/>
      </g>
      <g :fill="color"><polygon :points="cube.left" opacity=".83"/><polygon :points="cube.right" opacity=".6"/><polygon :points="cube.top"/></g>
      <path v-if="Number(step.id)<steps.length-1" d="M152 125H205M198 119L205 125 198 131" stroke="#4b7192" stroke-width="2.4" fill="none" pointer-events="none"/>
    </g>
  </svg></div>
</template>
<style scoped>
.sequence{max-height:290px;cursor:default;touch-action:auto}
</style>
