<template>
  <Tooltip :text="__('All times are in the site\'s timezone')">
    <!-- focusable, so the keyboard also shows the tooltip -->
    <span
      tabindex="0"
      class="inline-flex items-center gap-1.5 rounded-2 text-sm text-ink-gray-5 outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
    >
      <LucideGlobe class="size-4 shrink-0" />
      {{ timezone }}
    </span>
  </Tooltip>
</template>

<script setup lang="ts">
import { Tooltip } from "frappe-ui";
import LucideGlobe from "~icons/lucide/globe";
import { __ } from "@/translation";

defineProps<{ timezone: string }>();
</script>
