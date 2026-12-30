<script setup lang="ts">
import { useInterfaceText } from '@/features/session/composables/useInterfaceText'
import { computed, h, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useThemeVars, type MenuOption } from 'naive-ui'
import {
  EXPANDED_SIDEBAR_MENU_THEME,
  HOME_MENU_PATH,
  menuKey,
  SIDEBAR_MENU_GEOMETRY,
  type ProjectMenuOption
} from '@/app/services/mainMenu'

const t = useInterfaceText()
const props = defineProps<{ options: ProjectMenuOption[]; collapsed: boolean }>()
const router = useRouter()
const route = useRoute()
const theme = useThemeVars()
const hint = ref<{ text: string; x: number; y: number }>()
const visibleOptions = computed(() => {
  const options = props.options.filter((item) => item.key !== HOME_MENU_PATH)
  return props.collapsed
    ? options.flatMap((item) => (item.type === 'group' ? (item.children ?? []) : [item]))
    : options
})

const selected = computed(() => menuKey(route))

function hideHint() {
  hint.value = undefined
}
watch([selected, () => props.collapsed], hideHint)

function nodeProps(option: MenuOption) {
  if (typeof option.hint !== 'string') return {}
  const text = option.hint
  const showHint = (event: Event) => {
    // The collapsed menu already opens its own right-hand tooltip or submenu.
    if (props.collapsed) return
    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
    hint.value = { text, x: rect.right, y: rect.top + rect.height / 2 }
  }
  return {
    tabindex: 0,
    'aria-disabled': option.disabled ? 'true' : undefined,
    'aria-description': text,
    onMouseenter: showHint,
    onMouseleave: hideHint,
    onFocus: showHint,
    onBlur: hideHint,
    onKeydown(event: KeyboardEvent) {
      if (event.key === 'Escape') hideHint()
      if (event.key !== 'Enter' && event.key !== ' ') return
      event.preventDefault()
      if (option.disabled) return
      const row = event.currentTarget as HTMLElement
      if (option.children && props.collapsed)
        row.parentElement?.dispatchEvent(new MouseEvent('mouseenter'))
      else (row.firstElementChild as HTMLElement)?.click()
    }
  }
}

function renderLabel(option: MenuOption) {
  const label = String(option.label)
  if (option.disabled && props.collapsed) return label + ' · ' + t('Coming soon')
  if (option.disabled)
    return h('span', { class: 'coming-soon' }, [label, h('small', t('Coming soon'))])
  return label
}

function navigate(key: string) {
  hideHint()
  void router.push(key)
}
</script>

<template>
  <nav class="sider-navigation" :aria-label="t('Main navigation')" @scroll="hideHint">
    <n-menu
      :options="visibleOptions"
      :theme-overrides="collapsed ? undefined : EXPANDED_SIDEBAR_MENU_THEME"
      :value="selected"
      v-bind="SIDEBAR_MENU_GEOMETRY"
      :node-props="nodeProps"
      :render-label="renderLabel"
      accordion
      @update:value="navigate"
    />
    <n-tooltip
      v-if="hint"
      :show="true"
      trigger="manual"
      placement="right"
      :x="hint.x"
      :y="hint.y"
      :animated="false"
      :style="{ maxWidth: '300px' }"
    >
      {{ hint.text }}
    </n-tooltip>
  </nav>
</template>

<style scoped>
.sider-navigation {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.sider-navigation :deep(.n-menu:not(.n-menu--collapsed) .n-menu-item),
.sider-navigation :deep(.n-menu:not(.n-menu--collapsed) .n-submenu) {
  margin-top: 2px;
}
.sider-navigation :deep(.n-menu-item-group-title) {
  height: 24px;
  text-transform: uppercase;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.05em;
  color: v-bind('theme.textColor2');
}
.sider-navigation :deep(.n-menu-item:focus-visible) {
  outline: 2px solid v-bind('theme.primaryColor');
  outline-offset: -3px;
}
.sider-navigation :deep(.coming-soon) {
  display: grid;
  line-height: 1.25;
}
.sider-navigation :deep(.coming-soon small) {
  font-size: 11px;
}
</style>
