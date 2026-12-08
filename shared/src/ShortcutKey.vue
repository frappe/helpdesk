<template>
  <KeyboardShortcut
    :combo="combo"
    bg
    class="[&>kbd]:rounded-1 [&>kbd]:border [&>kbd]:border-outline-gray-2 [&>kbd]:bg-transparent [&>kbd]:font-sans [&>kbd]:text-ink-gray-5"
    :class="SIZES[size]"
  />
</template>

<script setup lang="ts">
import { KeyboardShortcut } from "frappe-ui";

/** frappe-ui's key chips in their upcoming `variant="outline"` look and sizes (frappe/frappe-ui#1408). */
withDefaults(defineProps<{ combo: string; size?: "sm" | "md" | "lg" }>(), {
  size: "md",
});

// Top padding moves Inter down to optical centre (1px at sm and md, 0.5px at
// lg); icons were already centred, so they move back up.
const SIZES = {
  sm: "[&>kbd]:h-4 [&>kbd]:min-w-4 [&>kbd]:px-0.5 [&>kbd]:text-2xs [&>kbd]:pt-0.5 [&>kbd>span]:-translate-y-px",
  md: "[&>kbd]:h-5 [&>kbd]:min-w-5 [&>kbd]:px-1 [&>kbd]:text-xs [&>kbd]:pt-0.5 [&>kbd>span]:-translate-y-px",
  lg: "[&>kbd]:h-6 [&>kbd]:min-w-6 [&>kbd]:px-1.5 [&>kbd]:text-sm [&>kbd]:pt-px [&>kbd>span]:-translate-y-[0.5px]",
};
</script>
