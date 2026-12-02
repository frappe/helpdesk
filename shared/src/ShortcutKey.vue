<template>
  <span class="inline-flex items-center gap-1">
    <kbd
      v-for="(key, index) in keyList"
      :key="index"
      class="flex h-5 min-w-5 items-center justify-center rounded-1 bg-surface-gray-2 px-1 font-sans text-sm text-ink-gray-5"
    >
      {{ key }}
    </kbd>
  </span>
</template>

<script setup lang="ts">
import { computed } from "vue";

/** Space-separated keys render as separate caps: "L A" -> [L][A]. */
const props = defineProps<{ keys: string }>();

const keyList = computed(() => props.keys.trim().split(/\s+/));
</script>
