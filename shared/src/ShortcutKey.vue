<template>
  <span class="inline-flex items-center gap-1">
    <kbd
      v-for="(key, index) in keyList"
      :key="index"
      class="flex items-center justify-center rounded-1 bg-surface-gray-2 font-sans"
      :class="
        size === 'sm'
          ? 'h-4 min-w-4 px-1 text-[10px] font-medium text-ink-gray-7'
          : 'h-5 min-w-5 px-1 text-sm text-ink-gray-5'
      "
    >
      {{ key }}
    </kbd>
  </span>
</template>

<script setup lang="ts">
import { computed } from "vue";

/** Space-separated keys render as separate caps: "L A" -> [L][A]. */
const props = defineProps<{ keys: string; size?: "sm" }>();

const keyList = computed(() => props.keys.trim().split(/\s+/));
</script>
