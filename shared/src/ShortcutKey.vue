<template>
  <KeyboardShortcut
    :combo="combo"
    bg
    class="[&>kbd]:rounded-1 [&>kbd]:border [&>kbd]:border-outline-gray-2 [&>kbd]:bg-transparent [&>kbd]:font-[inherit] [&>kbd]:text-ink-gray-5 [&>kbd]:pt-px [&>kbd>span]:-translate-y-px"
    :class="SIZES[size]"
  />
</template>

<script setup lang="ts">
import { KeyboardShortcut } from "frappe-ui";

/** frappe-ui's key chips in their upcoming `variant="outline"` look and sizes (frappe/frappe-ui#1408). */
// #1408 centres key text with `text-box` trimming; 1.3.0 has no text element to
// trim, so `pt-px` stands in and icons, centred already, go back up.
withDefaults(defineProps<{ combo: string; size?: "sm" | "md" | "lg" }>(), {
  size: "md",
});

const SIZES = {
  sm: "[&>kbd]:h-4 [&>kbd]:min-w-4 [&>kbd]:px-0.5 [&>kbd]:text-2xs",
  md: "[&>kbd]:h-5 [&>kbd]:min-w-5 [&>kbd]:px-1 [&>kbd]:text-xs",
  lg: "[&>kbd]:h-6 [&>kbd]:min-w-6 [&>kbd]:px-1.5 [&>kbd]:text-sm",
};
</script>
