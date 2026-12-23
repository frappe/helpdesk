<template>
  <svg
    width="16"
    height="16"
    viewBox="0 0 16 16"
    fill="none"
    aria-hidden="true"
    class="shrink-0 text-ink-gray-7"
  >
    <path
      v-if="status === 'In Progress'"
      fill="currentColor"
      fill-rule="evenodd"
      clip-rule="evenodd"
      d="M8 15A7 7 0 1 0 8 1a7 7 0 0 0 0 14Zm0-1.75a5.25 5.25 0 1 1 0-10.5 5.25 5.25 0 0 1 0 10.5Zm2.828-2.422A4 4 0 0 1 8 12V4a4 4 0 0 1 2.828 6.828Z"
    />
    <path
      v-else-if="status === 'Done'"
      fill="currentColor"
      fill-rule="evenodd"
      clip-rule="evenodd"
      d="M8 15A7 7 0 1 0 8 1a7 7 0 0 0 0 14Zm3.173-9.015a.5.5 0 0 0-.772-.636l-3.45 4.183L5.612 7.8a.5.5 0 1 0-.792.612l1.725 2.228a.5.5 0 0 0 .781.013l3.848-4.667Z"
    />
    <path
      v-else-if="status === 'Canceled'"
      fill="currentColor"
      fill-rule="evenodd"
      clip-rule="evenodd"
      d="M8 15A7 7 0 1 0 8 1a7 7 0 0 0 0 14ZM5.146 5.146a.5.5 0 0 0 0 .708L7.293 8l-2.147 2.146a.5.5 0 0 0 .708.708L8 8.707l2.146 2.147a.5.5 0 0 0 .708-.708L8.707 8l2.147-2.146a.5.5 0 0 0-.708-.708L8 7.293 5.854 5.146a.5.5 0 0 0-.708 0Z"
    />
    <path
      v-else
      fill="currentColor"
      fill-rule="evenodd"
      clip-rule="evenodd"
      d="M8 13A5 5 0 1 0 8 3a5 5 0 0 0 0 10Zm0 2A7 7 0 1 0 8 1a7 7 0 0 0 0 14Z"
    />
  </svg>
</template>

<script setup lang="ts">
import type { TaskStatus } from "@/composables/useTicketTasks";

defineProps<{ status: TaskStatus }>();
</script>
