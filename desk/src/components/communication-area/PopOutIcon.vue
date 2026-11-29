<template>
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.5"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <rect x="3" y="4" width="18" height="16" rx="2.5" />
    <rect
      v-if="dock"
      x="6"
      y="13.5"
      width="12"
      height="3.5"
      rx="1"
      fill="currentColor"
      stroke="none"
    />
    <rect
      v-else
      x="11"
      y="7"
      width="7"
      height="5.5"
      rx="1"
      fill="currentColor"
      stroke="none"
    />
  </svg>
</template>

<script setup lang="ts">
/** The composer as a block: raised to a corner to pop out, on the bottom edge to `dock`. */
defineProps<{ dock?: boolean }>();
</script>
