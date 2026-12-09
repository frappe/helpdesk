<!-- The seam on the sidebar's edge: click it, or the round button shown on hover, to collapse or expand. Goes right after the `peer/sidebar` Sidebar, in a wrapper as wide as it. -->
<template>
  <div
    class="peer/edge absolute inset-y-0 start-full z-10 w-2 -translate-x-1/2 rtl:translate-x-1/2"
    :class="
      collapsed
        ? 'cursor-e-resize rtl:cursor-w-resize'
        : 'cursor-w-resize rtl:cursor-e-resize'
    "
    aria-hidden="true"
    @click="emit('toggle')"
  />

  <button
    type="button"
    class="absolute bottom-1/3 start-full z-20 flex size-6 -translate-x-1/2 translate-y-1/2 items-center justify-center rounded-full border border-outline-gray-2 bg-surface-base text-ink-gray-5 opacity-0 shadow-sm transition-opacity hover:bg-surface-gray-2 hover:opacity-100 focus-visible:opacity-100 focus-visible:focus-ring peer-hover/edge:opacity-100 peer-hover/sidebar:opacity-100 rtl:translate-x-1/2"
    :aria-label="collapsed ? __('Expand sidebar') : __('Collapse sidebar')"
    :aria-expanded="!collapsed"
    @click="emit('toggle')"
  >
    <span
      class="lucide-chevron-left size-4 transition-transform"
      :class="collapsed ? 'rotate-180 rtl:rotate-0' : 'rtl:rotate-180'"
      aria-hidden="true"
    />
  </button>
</template>

<script setup lang="ts">
import { __ } from "@/translation";

defineProps<{ collapsed?: boolean }>();

const emit = defineEmits<{ toggle: [] }>();
</script>
