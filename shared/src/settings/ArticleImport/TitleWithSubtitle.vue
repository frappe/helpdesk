<template>
  <div class="min-w-0">
    <p class="truncate text-base-medium text-ink-gray-8">{{ title }}</p>
    <p
      class="mt-0.5 max-w-xs truncate text-sm text-ink-gray-5"
      :title="subtitle"
    >
      {{ subtitle }}
    </p>
  </div>
</template>

<script setup lang="ts">
defineProps<{ title: string; subtitle: string }>();
</script>
