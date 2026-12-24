<script>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'

const installed = ref(window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true)
const visible = ref(false)
const available = ref(false)
const pending = ref(false)
const feedback = ref('')
let deferred
function ready(event) {
  if (!event.prompt) return
  event.preventDefault()
  deferred = event
  available.value = true
}
function complete() {
  deferred = null
  installed.value = true
  visible.value = false
}
async function install() {
  if (!deferred || pending.value) return
  const prompt = deferred
  deferred = null
  pending.value = true
  available.value = false
  try {
    await prompt.prompt()
    const result = await prompt.userChoice
    if (result.outcome === 'dismissed') feedback.value = '설치를 취소했습니다. 브라우저 메뉴에서 다시 설치할 수 있습니다.'
    else if (!installed.value) feedback.value = '브라우저에서 설치 결과를 확인해 주세요.'
  } catch {
    feedback.value = '브라우저 메뉴에서 아래 순서대로 설치해 주세요.'
  } finally {
    pending.value = false
  }
}
window.addEventListener('beforeinstallprompt', ready)
window.addEventListener('appinstalled', complete)
</script>
<script setup>
const router = useRouter()
function openGuide() { visible.value = true }
onMounted(() => {
  window.addEventListener('hashchange', sync)
  sync()
})
function sync() {
  if (location.hash === '#install' && !installed.value) {
    openGuide()
    router.replace({ hash: '' })
  }
}
onBeforeUnmount(() => {
  visible.value = false
  window.removeEventListener('hashchange', sync)
})
</script>
<template>
  <div v-if="!installed" class="install-entry">
    <button type="button" class="install-link" @click="openGuide" aria-haspopup="dialog">앱 설치</button>
    <Teleport to="body">
      <dialog v-if="visible" :ref="el => el && !el.open && el.showModal()" @cancel="visible=false" @click.self="visible=false" aria-labelledby="install-title" class="pwa-guide">
        <div>
          <h2 id="install-title">ERP Copilot 앱 설치</h2>
          <p>이 포털을 별도 창으로 실행합니다. 설치 후에도 포털 서버가 켜져 있어야 하며 로그인 권한은 그대로입니다.</p>
          <button v-if="available" class="primary" type="button" :disabled="pending" @click="install">이 기기에 설치</button>
          <p v-if="feedback" role="status">{{feedback}}</p>
          <dl>
            <dt>Chrome · Edge</dt><dd>주소창의 설치 아이콘이나 브라우저 메뉴에서 앱 설치를 선택하세요.</dd>
            <dt>iPhone · iPad</dt><dd>Safari에서 공유를 누르고 ‘홈 화면에 추가’를 선택하세요. 웹 앱으로 열기를 켜고 추가합니다.</dd>
            <dt>Mac · Safari</dt><dd>파일 메뉴에서 ‘Dock에 추가’를 선택하세요.</dd>
          </dl>
          <p>다른 기기에서 사용하려면 회사가 제공하는 HTTPS 포털 주소가 필요합니다.</p>
          <button class="dismiss" type="button" @click="visible=false">닫기</button>
        </div>
      </dialog>
    </Teleport>
  </div>
</template>
<style scoped>
.install-entry {display:inline-flex;align-items:center}
.install-entry button.install-link{background:transparent;border:1px solid currentColor;color:inherit;font-size:14px;line-height:1.25;padding:7px 12px;border-radius:7px;white-space:nowrap;cursor:pointer}
.identity .install-entry{margin-top:14px}
.pwa-guide{border:0;max-height:90dvh;width:min(450px,92vw);padding:0;border-radius:16px;color:#16314a;box-shadow:0 12px 54px #0002;margin:auto}
.pwa-guide::backdrop{background:#071e37a8}
.pwa-guide>div{padding:26px}
.pwa-guide h2{margin:0;font-size:22px}
.pwa-guide p,.pwa-guide dd,.pwa-guide dt{font-size:15px;line-height:1.6}
.pwa-guide p{color:#455a6b;margin:12px 0}
.pwa-guide dt{margin-top:12px;font-weight:700}
.pwa-guide dd{margin:3px 0 12px}
.pwa-guide button{width:100%;padding:12px;cursor:pointer}
.pwa-guide button.dismiss{background:#edf3f7;border:1px solid #ccd9e2;color:#143752;border-radius:8px}
</style>
