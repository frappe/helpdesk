<template>
  <SettingsLayoutBase
    :title="__('Agents')"
    :description="
      workingHoursList
        ? __(
            'Add agents, set their working hours and roles. Point at the tags to see the hours.'
          )
        : __('Add agents and set their roles.')
    "
  >
    <template #header-actions>
      <Button
        @click="() => setActiveSettingsTab('Invite Agents')"
        label="New"
        variant="solid"
        class="rtl:flex-row-reverse"
      >
        <template #prefix>
          <LucidePlus class="h-4 w-4 stroke-1.5" />
        </template>
      </Button>
    </template>
    <template #header-bottom>
      <div class="flex flex-wrap items-center gap-2 justify-between">
        <div class="relative grow basis-48">
          <TextInput
            :model-value="search"
            @update:model-value="search = $event"
            :placeholder="__('Search')"
            type="text"
            class="focus:ring-0 border-outline-gray-2"
            :debounce="300"
          >
            <template #prefix>
              <LucideSearch class="size-4" />
            </template>
          </TextInput>
          <Button
            v-if="search"
            icon="lucide-x"
            variant="ghost"
            @click="search = ''"
            class="absolute end-1 top-1/2 -translate-y-1/2"
          />
        </div>
        <Dropdown
          v-for="filter in workingHoursList
            ? [hoursOptions, dropdownOptions]
            : [dropdownOptions]"
          :key="filter[0].label"
          :options="filter"
          align="end"
        >
          <template #default="{ open }">
            <Button :label="filter.find((option) => option.checked)?.label">
              <template #suffix>
                <component
                  :is="open ? LucideChevronUp : LucideChevronDown"
                  class="h-4"
                />
              </template>
            </Button>
          </template>
          <template #item-label="{ item }">
            <button
              class="group flex text-ink-gray-6 gap-4 w-full justify-between items-center rounded-4 text-base"
              @click="item.onClick"
            >
              <div class="flex items-center justify-between flex-1">
                <span class="whitespace-nowrap">
                  {{ item.label }}
                </span>
                <LucideCheck
                  v-if="item.checked"
                  class="size-4 text-ink-gray-7"
                />
              </div>
            </button>
          </template>
        </Dropdown>
      </div>
    </template>
    <template #content>
      <div class="grow">
        <!-- first load only, centred as in Assignment Rules; a list resource has no .loading, only .list.loading -->
        <div
          v-if="agents.list.loading && !agents.data"
          class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
        >
          <LoadingIndicator class="w-4" />
        </div>
        <!-- Empty State -->
        <EmptyState
          v-if="agents.data && !agents.data.length"
          variant="badge"
          :icon="AgentIcon"
          title="No agent found"
          :description="
            activeFilter.length
              ? 'Try a different search or filter.'
              : 'Add one to get started.'
          "
        />
        <!-- Agent List: no row hover (user ask); only the role button has one -->
        <div v-if="agents.data?.length">
          <div
            class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 text-sm text-ink-gray-5"
            :class="columns"
          >
            <div class="text-p-sm">{{ __("Agent") }}</div>
            <div v-if="workingHoursList" class="hidden text-p-sm md:block">
              {{ __("Working hours") }}
            </div>
            <div v-if="isManager" class="hidden text-p-sm md:block">
              {{ __("Role") }}
            </div>
          </div>
          <hr class="mt-2" />
          <div v-for="(agent, index) in agents.data" :key="agent.agent_name">
            <div
              class="grid min-h-14 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 py-2.5"
              :class="columns"
            >
              <div class="flex min-w-0 items-center gap-x-2.5">
                <Avatar
                  :image="agent.user_image"
                  :label="agent.agent_name"
                  size="xl"
                />
                <div class="min-w-0">
                  <div class="flex items-center gap-2">
                    <p
                      class="min-w-0 break-words text-base-medium text-ink-gray-8 md:truncate"
                    >
                      {{ agent.agent_name }}
                    </p>
                    <Badge
                      v-if="!agent.is_active"
                      :label="__('Inactive')"
                      :theme="'gray'"
                      variant="subtle"
                    />
                  </div>
                  <div class="mt-0.5 truncate text-sm text-ink-gray-5">
                    {{ agent.email }}
                  </div>
                </div>
              </div>
              <!-- narrow: name and menu on top, hours and role on a row under them; md: grid cells again -->
              <div
                class="col-span-2 flex items-center justify-between gap-2 md:contents"
              >
                <AgentWorkingHours
                  v-if="workingHoursList"
                  class="md:col-start-2 md:row-start-1"
                  :model-value="recordsOf(agent)"
                  :records="workingHoursList.data || []"
                  :label="__('Working hours of {0}', [agent.agent_name])"
                  @update:model-value="setWorkingHours(agent, $event)"
                />
                <div
                  v-if="isManager"
                  class="flex shrink-0 md:row-start-1"
                  :class="
                    workingHoursList ? 'md:col-start-3' : 'md:col-start-2'
                  "
                >
                  <Dropdown :options="getRoles(agent.name)" align="end">
                    <template #default="{ open }">
                      <!-- -ms-1.5 puts the text under the Role header; only the hover fill bleeds -->
                      <button
                        type="button"
                        class="-ms-1.5 flex h-7 items-center gap-1 rounded-4 px-1.5 text-base text-ink-gray-7 hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
                        :class="{ 'bg-surface-gray-3': open }"
                        :aria-label="
                          __('Role of {0}: {1}', [
                            agent.agent_name,
                            getUserRole(agent.name) || __('none'),
                          ])
                        "
                      >
                        {{ getUserRole(agent.name) }}
                        <span
                          class="lucide-chevron-down size-3.5 text-ink-gray-5"
                          aria-hidden="true"
                        />
                      </button>
                    </template>
                  </Dropdown>
                </div>
              </div>
              <div
                class="col-start-2 row-start-1 flex justify-end"
                :class="workingHoursList ? 'md:col-start-4' : 'md:col-start-3'"
              >
                <Dropdown :options="getOptions(agent)" :key="agent" align="end">
                  <Button
                    icon="lucide-more-horizontal"
                    variant="ghost"
                    :aria-label="__('More for {0}', [agent.agent_name])"
                  />
                </Dropdown>
              </div>
            </div>
            <hr v-if="index !== agents.data.length - 1" />
          </div>
          <!-- Load More Button -->
          <div class="flex justify-center">
            <Button
              v-if="agents.hasNextPage"
              class="mt-3.5 p-2"
              @click="() => agents.next()"
              :loading="agents.list.loading"
              :label="__('Load More')"
              icon-left="lucide-refresh-cw"
            />
          </div>
        </div>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import LucideChevronUp from "~icons/lucide/chevron-up";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideCheck from "~icons/lucide/check";
import EmptyState from "@/components/EmptyState.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { useAuthStore } from "@/stores/auth";
import { useUserStore } from "@/stores/user";
import { __ } from "@/translation";
import {
  Avatar,
  Button,
  call,
  Dropdown,
  LoadingIndicator,
  toast,
} from "frappe-ui";
import { computed, h, onUnmounted, ref, watch } from "vue";
import AgentIcon from "../icons/AgentIcon.vue";
import { activeFilter, useAgents } from "./agents";
import { setActiveSettingsTab } from "./settingsModal";
import AgentWorkingHours from "./WorkingHours/AgentWorkingHours.vue";
import {
  recordsOf,
  useWorkingHoursList,
  whileAgentShifts,
} from "./WorkingHours/workingHours";

const { users, getUserRole, updateUserRoleCache } = useUserStore();
const { isManager } = useAuthStore();

const agentStore = useAgents();
const search = agentStore.search;
const agents = agentStore.agents;
// Only agent shifts use the working hours column and filter.
const workingHoursList = whileAgentShifts(useWorkingHoursList);

// Fixed tracks, so the header and every row share the same columns (mock A).
const columns = computed(() =>
  workingHoursList.value
    ? "md:grid-cols-[minmax(0,1fr)_15rem_7rem_1.75rem]"
    : "md:grid-cols-[minmax(0,1fr)_7rem_1.75rem]"
);

/** Sends only the added or removed record, so the agent's other hours stay even when this list is stale. */
async function setWorkingHours(agent, names: string[]) {
  const current = recordsOf(agent);
  const added = names.find((name) => !current.includes(name));
  const removed = current.find((name) => !names.includes(name));
  const record = added || removed;
  if (!record) return;
  const setLinked = (linked: boolean) => {
    agent.working_hours = linked
      ? [...(agent.working_hours ?? []), { working_hours: record }]
      : recordsOf(agent)
          .filter((name) => name !== record)
          .map((name) => ({ working_hours: name }));
  };
  setLinked(Boolean(added));
  try {
    await call(
      "helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours.update_agents",
      added
        ? { working_hours: record, add: [agent.name] }
        : { working_hours: record, remove: [agent.name] }
    );
  } catch (error) {
    setLinked(!added);
    toast.error(
      error?.messages?.[0] || __("Could not save the working hours.")
    );
  }
}

function getRoles(agent: string) {
  const agentRole = getUserRole(agent);
  const role = (label: string, icon: string) => ({
    label,
    icon,
    selected: agentRole === label,
    onClick: () => updateRole(agent, label),
  });
  const roles = [role("Agent", "lucide-user")];
  if (isManager) {
    roles.unshift(role("Manager", "lucide-briefcase"));
  }

  return roles;
}

function updateRole(agent: string, newRole: string) {
  const currentRole = getUserRole(agent);
  if (currentRole === newRole) {
    return;
  }

  call("helpdesk.helpdesk.doctype.hd_agent.hd_agent.update_agent_role", {
    user: agent,
    new_role: newRole,
  }).then(() => {
    updateUserRoleCache(agent, newRole);
    toast.success(__(`Role updated to ${newRole} successfully.`));
  });
}

function getOptions(agent) {
  let filters = agentStore.filters;
  return [
    {
      label: "Disable Agent",
      icon: "lucide-x-circle",
      theme: "red",
      onClick: async () => {
        await agentStore.updateAgent(agent.name, 0);
        agents.reload({ ...filters, search: search.value });
      },
      condition: () => agent.is_active,
    },
    {
      label: "Enable Agent",
      icon: "lucide-check-circle",
      onClick: async () => {
        await agentStore.updateAgent(agent.name, 1);
        agents.reload({ ...filters, search: search.value });
      },
      condition: () => !agent.is_active,
    },
  ];
}

const dropdownOptions = computed(() =>
  [
    { label: "All", value: ["in", [0, 1]] },
    { label: "Active", value: ["=", 1] },
    { label: "Inactive", value: ["=", 0] },
  ].map(({ label, value }) => ({
    label,
    checked: activeFilter.value === label,
    onClick: () => {
      agentStore.filters["is_active"] = value;
      activeFilter.value = label;
    },
  }))
);

// Filters on the child table rows; "is not set" keeps the agents with no rows ("Any time").
const HOURS_FILTER = "working_hours.working_hours";
const hoursFilter = ref<string | null>(null);
const hoursOptions = computed(() =>
  [
    { label: __("All working hours"), value: null },
    { label: __("Any time"), value: "" },
    ...(workingHoursList.value?.data ?? []).map((record) => ({
      label: record.name,
      value: record.name,
    })),
  ].map(({ label, value }) => ({
    label,
    checked: hoursFilter.value === value,
    onClick: () => filterByHours(value),
  }))
);

function filterByHours(value: string | null) {
  hoursFilter.value = value;
  if (value == null) {
    // the store merges its filters into the list's, so drop the key from both
    delete agents.filters[HOURS_FILTER];
    delete agentStore.filters[HOURS_FILTER];
    return;
  }
  agentStore.filters[HOURS_FILTER] = value || ["is", "not set"];
}

// A hidden filter must not keep narrowing the list.
watch(workingHoursList, (list) => {
  if (!list && hoursFilter.value != null) filterByHours(null);
});

// The users store loads once per page, so an agent added since then has no role in it.
let usersReloaded = false;
watch(
  () => agents.data,
  (list) => {
    if (usersReloaded || !list?.some((agent) => !getUserRole(agent.name))) {
      return;
    }
    usersReloaded = true;
    users.reload();
  },
  { immediate: true }
);

onUnmounted(() => {
  agents.filters = {};
});
</script>
