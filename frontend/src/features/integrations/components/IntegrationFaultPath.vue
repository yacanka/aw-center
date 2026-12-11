<script setup lang="ts">
import {
  ArrowRight12Regular,
  Desktop20Regular,
  Dismiss12Regular,
  Warning16Regular
} from '@vicons/fluent'
import { useThemeVars } from 'naive-ui'
import type { Component } from 'vue'

defineProps<{ target: string; stage: string; icon?: Component }>()
const theme = useThemeVars()
</script>

<template>
  <div
    class="fault-path"
    role="img"
    :aria-label="`AW Center → ${stage} (needs attention) → ${target}`"
  >
    <span class="node"><n-icon :component="Desktop20Regular" />AW Center</span>
    <span class="link"><n-icon :component="ArrowRight12Regular" /></span>
    <span class="node fault"><n-icon :component="Warning16Regular" />{{ stage }}</span>
    <span class="link interrupted"><n-icon :component="Dismiss12Regular" /></span>
    <span class="node"><n-icon v-if="icon" :component="icon" />{{ target }}</span>
  </div>
</template>

<style scoped>
.fault-path {
  display: flex;
  align-items: center;
  inline-size: 100%;
  max-inline-size: 30rem;
  color: v-bind('theme.textColor2');
  font-size: v-bind('theme.fontSizeMini');
  line-height: 1.25;
}
.node {
  display: flex;
  flex: 0 1 auto;
  align-items: center;
  justify-content: center;
  gap: 4px;
  padding: 4px 6px;
  min-width: 0;
  overflow-wrap: anywhere;
  text-align: center;
  border: 1px solid v-bind('theme.borderColor');
  border-radius: v-bind('theme.borderRadiusSmall');
  background: v-bind('theme.cardColor');
}
.node .n-icon {
  flex: none;
}
.fault {
  background: color-mix(in srgb, v-bind('theme.warningColor') 14%, v-bind('theme.cardColor'));
  border-color: color-mix(in srgb, v-bind('theme.warningColor') 72%, v-bind('theme.borderColor'));
}
.link {
  display: flex;
  flex: 1 0 12px;
  align-items: center;
  color: v-bind('theme.textColor3');
}
.link::before,
.interrupted::after {
  content: '';
  flex: 1;
  border-top: 1px solid currentColor;
}
.interrupted::before,
.interrupted::after {
  border-top-style: dashed;
}
.interrupted .n-icon {
  color: v-bind('theme.errorColor');
}
@container (max-width: 260px) {
  .fault-path {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 12px minmax(0, 1fr) 12px minmax(0, 1fr);
  }
  .node {
    flex-direction: column;
    align-self: stretch;
    padding: 4px 2px;
  }
}
</style>
