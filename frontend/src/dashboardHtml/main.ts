import { createApp } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import {
  create,
  NAlert,
  NButton,
  NCard,
  NDataTable,
  NFlex,
  NIcon,
  NModal,
  NProgress,
  NSpin,
  NEmpty,
  NSelect,
  NSwitch,
  NTab,
  NTabs,
  NTag,
  NText
} from 'naive-ui'
import { applyAppFontFamily } from '@/app/services/theme'
import { registerErrorLanguage } from '@/shared/api/errorLanguage'
import '@/app/styles/main.css'
import App from './App.vue'

applyAppFontFamily()
registerErrorLanguage(() => 'tr')
const data = document.getElementById('snapshot')!
const snapshot = JSON.parse(data.textContent!)
data.remove()
// Memory navigation leaves the host page and its URL untouched.
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:project?', name: 'dashboard', component: App }]
})
createApp(App, { snapshot })
  .use(router)
  .use(
    create({
      components: [
        NAlert,
        NButton,
        NCard,
        NDataTable,
        NFlex,
        NIcon,
        NModal,
        NProgress,
        NSpin,
        NEmpty,
        NSelect,
        NSwitch,
        NTab,
        NTabs,
        NTag,
        NText
      ]
    })
  )
  .mount('#app')
