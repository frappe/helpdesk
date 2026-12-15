<template>
  <Dropdown :options="menu" side="top" align="start">
    <button
      type="button"
      class="flex h-9 w-full min-w-0 items-center rounded-4 ps-1 text-start transition hover:bg-surface-gray-3 focus-visible:ring-0 focus-visible:focus-ring"
      :aria-label="authStore.userName"
    >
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
      <span
        class="min-w-0 truncate text-sm text-ink-gray-8 transition-all ease-in-out"
        :class="
          isCollapsed
            ? 'ms-0 w-0 overflow-hidden opacity-0'
            : 'ms-2 w-auto opacity-100'
        "
      >
        {{ authStore.userName }}
      </span>
    </button>
  </Dropdown>
</template>

<script setup lang="ts">
import { useAgentStatusStore } from "@/stores/agentStatus";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { Avatar, Dropdown } from "frappe-ui";
import { computed, h } from "vue";

const props = defineProps<{
  options: any[];
  isCollapsed?: boolean;
}>();

const authStore = useAuthStore();
const agentStatusStore = useAgentStatusStore();

const logout = {
  label: __("Log out"),
  icon: "lucide-log-out",
  theme: "red",
  onClick: () => authStore.logout(),
};

const menu = computed(() =>
  [[profileHeader()], props.options, [logout]].map((options) => ({
    group: "",
    hideLabel: true,
    options,
  }))
);

// disabled so it cannot be picked; the inline cursor beats the menu's not-allowed one
function profileHeader() {
  return {
    label: authStore.userName,
    disabled: true,
    slots: {
      item: () =>
        h(
          "div",
          {
            class: "flex items-center gap-2 px-2 py-1.5",
            style: { cursor: "default" },
          },
          [
            h(Avatar, {
              image: authStore.userImage,
              label: authStore.userName,
              size: "xl",
            }),
            h("div", { class: "flex min-w-0 flex-col gap-0.5" }, [
              h(
                "div",
                { class: "truncate text-sm font-semibold text-ink-gray-9" },
                authStore.userName
              ),
              h(
                "div",
                { class: "truncate text-xs text-ink-gray-5" },
                authStore.userEmail
              ),
            ]),
          ]
        ),
    },
  };
}
</script>
