<script setup>
defineProps({name:String})
const strokes={
  clip:'M19 12 10.5 20.5a5.66 5.66 0 0 1-8-8l10-10a4.24 4.24 0 0 1 6 6l-10 10a2.12 2.12 0 0 1-3-3l9-9',
  inbox:'M3 13l3-9h12l3 9v7H3zM3 13h5l1 3h6l1-3h5',
  check:'M17 3h3v18H4V3h3m1 0h8v4H8zM8 13l3 3 5-6',
  left:'M20 12H4m6-6-6 6 6 6',
  clock:'M12 7v5l3 2 M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0',
  flow:'M4 8h5V3H4zM15 21h5v-5h-5zM6.5 8v7q0 3.5 3.5 3.5h5M9 5.5h5q3.5 0 3.5 3.5v3m-3-3 3 3 3-3',
  cube:'M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5m-9 5v10M8 5l9 5',
  chat:'M5 4h14q2 0 2 2v10q0 2-2 2h-9l-5 3v-3q-2 0-2-2V6q0-2 2-2zM8 9h8m-8 4h5',
  document:'M5 2.5h9l5 5v14H5zM14 3v5h5M9 12h6m-6 4h5',
  table:'M3 4h18v16H3zM3 9h18M3 14h18M10 9v11',
  arrow:'M4 12h16m-6-6 6 6-6 6',
  right:'m9 6 6 6-6 6',
  user:'M5 20a7 6 0 0 1 14 0M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  zoom:'M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5',
  refresh:'M20 9a8 8 0 1 0 0 6m0-12v6h-6',
  search:'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0M15 15l6 6'
}
</script>
<template>
  <svg class="ui-icon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
    <path :d="strokes[name]"/>
  </svg>
</template>
<style scoped>
.ui-icon{flex:none;vertical-align:middle}
</style>
