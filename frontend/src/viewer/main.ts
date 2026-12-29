import { createApp } from 'vue'
import { createRouter, createWebHashHistory } from 'vue-router'
import {
  create,
  NAlert,
  NButton,
  NCard,
  NCollapse,
  NCollapseItem,
  NDataTable,
  NEmpty,
  NFlex,
  NGi,
  NGrid,
  NIcon,
  NModal,
  NPagination,
  NProgress,
  NScrollbar,
  NSelect,
  NSpin,
  NStatistic,
  NSwitch,
  NTab,
  NTabs,
  NTag,
  NText
} from 'naive-ui'
import '@/app/styles/main.css'
import { applyAppFontFamily } from '@/app/services/theme'
import { registerErrorLanguage } from '@/shared/api/errorLanguage'
import ViewerApp from './ViewerApp.vue'
import ViewerWorkspace from './ViewerWorkspace.vue'

applyAppFontFamily()
registerErrorLanguage(() => 'tr')
const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'projects', component: ViewerWorkspace },
    { path: '/:project', name: 'dashboard', component: ViewerWorkspace },
    { path: '/:project/documents', name: 'compdocs', component: ViewerWorkspace },
    { path: '/:pathMatch(.*)*', redirect: '/' }
  ]
})

createApp(ViewerApp)
  .use(router)
  .use(
    create({
      components: [
        NAlert,
        NButton,
        NCard,
        NCollapse,
        NCollapseItem,
        NDataTable,
        NEmpty,
        NFlex,
        NGi,
        NGrid,
        NIcon,
        NModal,
        NPagination,
        NProgress,
        NScrollbar,
        NSelect,
        NSpin,
        NStatistic,
        NSwitch,
        NTab,
        NTabs,
        NTag,
        NText
      ]
    })
  )
  .mount('#viewer')
