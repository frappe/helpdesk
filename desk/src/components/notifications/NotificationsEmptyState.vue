<template>
  <div class="relative h-full min-h-60">
    <EmptyState
      variant="badge"
      :title="__('You\'re all caught up')"
      :description="__('No unread notifications at the moment.')"
      :icon="LucideBellCheck"
      :on-clear-filters="
        notificationStore.category ? notificationStore.resetFilters : undefined
      "
    />
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import { useNotificationStore } from "@/stores/notification";
import { __ } from "@/translation";
import LucideBellCheck from "~icons/lucide/bell-check";

const notificationStore = useNotificationStore();
</script>
