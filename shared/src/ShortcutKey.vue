<template>
  <KeyboardShortcut
    :combo="combo"
    bg
    class="[&>kbd]:border [&>kbd]:border-outline-gray-2 [&>kbd]:bg-transparent [&>kbd]:font-sans [&>kbd]:text-ink-gray-5"
    :class="{
      '[&[data-bg]]:gap-1 [&>kbd]:h-5 [&>kbd]:min-w-5 [&>kbd]:px-1 [&>kbd]:text-sm':
        size === 'sm',
    }"
  />
</template>

<script setup lang="ts">
import { KeyboardShortcut } from "frappe-ui";

/** frappe-ui's key chips in its upcoming `variant="outline"` look (frappe/frappe-ui#1408). */
withDefaults(defineProps<{ combo: string; size?: "sm" | "md" }>(), {
  size: "md",
});
</script>
