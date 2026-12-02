<template>
  <FrappeKeyboardShortcut
    :combo="combo"
    bg
    class="[&[data-bg]]:gap-1 [&>kbd]:h-5 [&>kbd]:min-w-5 [&>kbd]:px-1 [&>kbd]:font-sans [&>kbd]:text-sm [&>kbd]:text-ink-gray-5"
  />
</template>

<script setup lang="ts">
import { KeyboardShortcut as FrappeKeyboardShortcut } from "frappe-ui";

/** frappe-ui's key chips, sized like Gameplan's. */
defineProps<{ combo: string }>();
</script>
