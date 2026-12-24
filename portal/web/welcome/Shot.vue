<script setup>
import { shots } from './examples'
import { image } from './image'
defineProps({n: {type:Number,required:true}})
</script>
<template>
  <figure>
    <button @click="$emit('open',n)" :aria-label="shots[n][1]+' 확대'">
      <img :src="image(n)" :alt="shots[n][2]" width="1366" height="768">
      <span><svg><use href="#zoom"/></svg></span>
    </button>
    <figcaption>시연 화면 · {{shots[n][2]}}</figcaption>
  </figure>
</template>
