<template>
  <KeyboardShortcut
    :combo="combo"
    bg
    class="[&>kbd]:border [&>kbd]:border-outline-gray-2 [&>kbd]:bg-transparent [&>kbd]:font-sans [&>kbd]:text-ink-gray-5"
  />
</template>

<script setup lang="ts">
import { KeyboardShortcut } from "frappe-ui";

/** frappe-ui's key chips in its upcoming `variant="outline"` look (frappe/frappe-ui#1408). */
defineProps<{ combo: string }>();
</script>
