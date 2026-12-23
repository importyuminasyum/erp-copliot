<script setup>
import {ref} from 'vue'
const root=ref()
const width=ref(36)
try {width.value=Math.min(70,Math.max(27,Number(localStorage.getItem('flow.split'))||36))} catch{}
function set(value){
  width.value=Math.min(70,Math.max(27,Math.round(value)))
  try {localStorage.setItem('flow.split',String(width.value))} catch{}
}
function drag(e){
  if (!e.currentTarget.hasPointerCapture(e.pointerId)) return
  const rect=root.value.getBoundingClientRect()
  set(100*(rect.right-e.clientX-8)/(rect.width-16))
}
</script>
<template>
  <div class="resizable" ref="root" :style="{'--panel':width+'%'}">
    <div class="primary-pane"><slot/></div>
    <div role="separator" tabindex="0" aria-label="상세 패널 너비" aria-orientation="vertical"
      :aria-valuenow="width" aria-valuemin="27" aria-valuemax="70"
      title="드래그 또는 방향키로 조절 · 더블 클릭으로 초기화" class="divider"
      @pointerdown.prevent="$event.currentTarget.setPointerCapture($event.pointerId)" @pointermove="drag"
      @keydown.left.prevent="set(width+3)" @keydown.right.prevent="set(width-3)" @keydown.home.prevent="set(36)" @dblclick="set(36)"/>
    <aside class="side-pane"><slot name="panel"/></aside>
  </div>
</template>
<style>
.page:has(.resizable){max-width:1632px;padding-top:18px}
.page:has(.resizable) .heading{margin-bottom:10px}
.events{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.events button{padding:5px 8px;min-height:29px;font-size:13px}
.events .warn{background:#fff0ea;border-color:#efb299}
.resizable{display:grid;grid-template-columns:minmax(0,1fr) 16px var(--panel);align-items:start;margin:16px 0}
.primary-pane,.side-pane{min-width:0;overflow-wrap:anywhere}
.primary-pane{position:sticky;top:12px;max-height:calc(100vh - 24px);overflow:auto}
.divider{cursor:col-resize;touch-action:none;align-self:stretch;position:relative;min-height:260px;user-select:none}
.divider:after,.divider:before{content:'';position:absolute;top:0;bottom:0;left:7px;width:2px;background:#cbd9e3}
.divider:after{top:95px;height:72px;width:6px;left:5px;border-radius:4px;background:#6f93a4}
.divider:hover:after,.divider:focus-visible:after{background:var(--teal)}
.resizable .card{padding:16px}
.resizable .steps{display:grid;grid-template-columns:repeat(var(--steps),minmax(0,1fr));gap:14px;container-type:inline-size}
.resizable .steps button{min-width:0;padding:8px;overflow-wrap:anywhere}
.resizable .steps button:not(:last-child):after{left:100%}
@container (max-width:620px){.resizable .steps button{padding:4px}.resizable .steps :is(small,strong,span){font-size:clamp(10px,2.5cqw,13px);padding:0}}
@media(max-width:790px){.resizable{display:block}.divider{display:none}.primary-pane{position:static;max-height:none}}
</style>
