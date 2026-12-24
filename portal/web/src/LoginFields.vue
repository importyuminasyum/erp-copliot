<script setup>
import { ref } from 'vue'
import { session } from './api'
import Icon from './Icon.vue'

defineProps({busy:Boolean, passwordOnly:Boolean, submitLabel:{type:String,default:'로그인'}})
const emit = defineEmits(['login'])
const username = ref(''), password = ref('')
function submit(key) {
  emit('login', key ? {key} : {username:username.value,password:password.value})
  password.value = ''
}
</script>
<template>
      <div v-if="session.roles.length && !passwordOnly" class="roles">
        <button v-for="r in session.roles" :key="r.key" :disabled="busy" @click="submit(r.key)">
          <strong>{{r.name}}</strong><small>{{r.detail}}</small><Icon name="right"/>
        </button>
      </div>
      <form v-else-if="session.mode" class="stack" @submit.prevent="submit()">
        <label>아이디<input v-model="username" :disabled="busy" maxlength="512" autocomplete="username" required></label>
        <label>비밀번호<input v-model="password" :disabled="busy" maxlength="512" type="password" autocomplete="current-password" required></label>
        <button class="primary" :disabled="busy">{{submitLabel}}</button>
      </form>
</template>
