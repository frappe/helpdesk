<template>
  <Dropdown
    :options="menu"
    side="top"
    align="start"
    :match-trigger-width="!isCollapsed"
  >
    <Button
      variant="ghost"
      class="!h-9 w-full min-w-0 !justify-start !gap-0 !pe-0 !ps-1"
      :aria-label="authStore.userName"
    >
      <template #prefix>
        <Avatar
          :image="authStore.userImage"
          :label="authStore.userName"
          size="md"
          class="shrink-0"
        >
          <template v-if="agentStatusStore.myStatus" #indicator>
            <span
              class="block size-full rounded-full"
              :class="agentStatusStore.statusColor(agentStatusStore.myStatus)"
            />
          </template>
        </Avatar>
      </template>
      <span
        class="text-sm transition-all ease-in-out"
        :class="isCollapsed ? 'ms-0 opacity-0' : 'ms-2 opacity-100'"
      >
        {{ authStore.userName }}
      </span>
    </Button>
  </Dropdown>
</template>

<script setup lang="ts">
import { useAgentStatusStore } from "@/stores/agentStatus";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { Avatar, Button, Dropdown } from "frappe-ui";
import { computed, h } from "vue";
import UserMenuHeader from "./UserMenuHeader.vue";

const props = defineProps<{
  options: any[];
  isCollapsed?: boolean;
}>();

const authStore = useAuthStore();
const agentStatusStore = useAgentStatusStore();

const menu = computed(() => [
  { group: __("Profile"), hideLabel: true, options: [profileHeader()] },
  { group: __("Settings"), hideLabel: true, options: props.options },
  { group: __("Log out"), hideLabel: true, options: [logoutRow()] },
]);

// disabled so it cannot be picked
function profileHeader() {
  return {
    label: authStore.userName,
    disabled: true,
    slots: { item: () => h(UserMenuHeader, { class: "user-menu-header" }) },
  };
}

function logoutRow() {
  return {
    label: __("Log out"),
    icon: "lucide-log-out",
    theme: "red",
    onClick: () => authStore.logout(),
  };
}
</script>

<style>
/* the user button's width, for what cannot match it: the status submenu, and this menu when the sidebar is collapsed */
.menu-content:has(.user-menu-header, .status-dot) {
  @apply min-w-[223px];
}
</style>
