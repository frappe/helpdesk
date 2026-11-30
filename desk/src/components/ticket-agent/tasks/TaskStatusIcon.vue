<template>
  <svg
    width="16"
    height="16"
    viewBox="0 0 16 16"
    fill="none"
    aria-hidden="true"
    :class="colorClass"
    class="shrink-0"
  >
    <template v-if="status === 'Done'">
      <circle cx="8" cy="8" r="7" fill="currentColor" />
      <path
        d="m5 8.2 2 2 4-4.2"
        class="stroke-ink-white"
        stroke-width="1.5"
        stroke-linecap="round"
        stroke-linejoin="round"
      />
    </template>
    <template v-else>
      <circle cx="8" cy="8" r="6" stroke="currentColor" stroke-width="1.5" />
      <path
        v-if="status === 'In Progress'"
        d="M8 4.5a3.5 3.5 0 0 1 0 7z"
        fill="currentColor"
      />
      <path
        v-if="status === 'Canceled'"
        d="m6 6 4 4M10 6l-4 4"
        stroke="currentColor"
        stroke-width="1.5"
        stroke-linecap="round"
      />
    </template>
  </svg>
</template>

<script setup lang="ts">
import type { TaskStatus } from "@/composables/useTicketTasks";
import { computed } from "vue";

const props = defineProps<{ status: TaskStatus }>();

const colorClass = computed(
  () =>
    ({
      "In Progress": "text-ink-gray-7",
      Done: "text-ink-gray-7",
    }[props.status] || "text-ink-gray-5")
);
</script>
