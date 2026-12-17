<template>
  <LayoutHeader>
    <template #left-header>
      <Breadcrumbs
        :items="[
          { label: __('Notifications'), route: { name: 'Notifications' } },
        ]"
      />
    </template>
    <template #right-header>
      <Tooltip :text="__('Mark all as read')">
        <div>
          <Button
            :label="__('Mark all as read')"
            @click="() => controller.markAllAsRead()"
          >
            <template #prefix>
              <LucideCheckCheck class="h-4 w-4" />
            </template>
          </Button>
        </div>
      </Tooltip>
    </template>
  </LayoutHeader>
  <NotificationPanel
    v-bind="controller"
    @mark-as-read="handleNotificationClick"
    @mark-all-as-read="controller.markAllAsRead"
    @load-more="controller.loadMore"
  >
    <template #header><NotificationFilters /></template>
    <template #empty><NotificationsEmptyState /></template>
  </NotificationPanel>
</template>
<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import NotificationFilters from "@/components/notifications/NotificationFilters.vue";
import NotificationsEmptyState from "@/components/notifications/NotificationsEmptyState.vue";
import { useNotificationStore } from "@/stores/notification";
import { __ } from "@/translation";
import { NotificationLog, NotificationPanel } from "@framework/ui";
import { Breadcrumbs, Tooltip } from "frappe-ui";
import { onUnmounted } from "vue";
import { useRouter } from "vue-router";

const notificationStore = useNotificationStore();
const controller = notificationStore.controller;
const router = useRouter();

function handleNotificationClick(n: NotificationLog) {
  controller.markAsRead(n.name);
  const route = notificationStore.routeFor(n);
  if (route) router.push(route);
}

onUnmounted(notificationStore.resetFilters);
</script>
