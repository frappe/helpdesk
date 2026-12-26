<template>
  <section
    class="flex min-h-0 flex-1 flex-col gap-3"
    :aria-label="__('Agents')"
  >
    <p v-if="hasAgents" class="text-p-sm text-ink-gray-6">
      {{ __("Agents who work these hours.") }}
    </p>
    <div v-if="hasAgents" class="flex items-center justify-end gap-2">
      <TextInput
        v-model="search"
        type="text"
        class="min-w-0 flex-1"
        :placeholder="__('Search agents')"
        :aria-label="__('Search agents')"
      >
        <template #prefix>
          <span class="lucide-search size-4" aria-hidden="true" />
        </template>
      </TextInput>
      <Button
        class="shrink-0"
        :label="__('Add agents')"
        icon-left="lucide-plus"
        @click="showAdd = true"
      />
    </div>
    <!-- with hasMore, paging stays even when pending changes hide every loaded row -->
    <div v-if="rows.length || hasMore" class="-mx-2 min-h-0 overflow-y-auto">
      <template v-for="(agent, index) in rows" :key="agent.name">
        <div
          class="flex min-h-14 items-center gap-x-2.5 rounded-4 px-2 py-2 hover:bg-surface-sidebar"
        >
          <Avatar
            :image="agent.user_image"
            :label="agent.agent_name"
            size="xl"
          />
          <span class="flex min-w-0 flex-1 flex-col">
            <span class="truncate text-base-medium text-ink-gray-8">
              {{ agent.agent_name }}
            </span>
            <span class="mt-0.5 truncate text-sm text-ink-gray-5">
              {{ agent.email }}
            </span>
          </span>
          <Button
            variant="ghost"
            icon="lucide-x"
            :aria-label="__('Remove {0}', [agent.agent_name])"
            @click="remove(agent)"
          />
        </div>
        <hr v-if="index < rows.length - 1" class="mx-2" />
      </template>
      <div v-if="hasMore" class="px-2 pt-3">
        <Button
          :label="__('Load more')"
          :loading="resource.loading"
          @click="loadMore"
        />
      </div>
    </div>
    <div
      v-else-if="resource.loading"
      class="flex justify-center py-6"
      :aria-label="__('Loading agents')"
    >
      <LoadingIndicator class="w-4" />
    </div>
    <div
      v-else
      class="flex flex-col items-center gap-3 rounded-6 border border-dashed border-outline-gray-2 px-3 py-6 text-center"
    >
      <p class="text-p-sm text-ink-gray-5">
        {{
          search
            ? __("No agent matches.")
            : __(
                "No agents work these hours. Auto-assignment uses these hours only for agents you add here."
              )
        }}
      </p>
      <Button
        v-if="!hasAgents"
        :label="__('Add agents')"
        icon-left="lucide-plus"
        @click="showAdd = true"
      />
    </div>
    <AddAgentsDialog
      v-model:open="showAdd"
      :record="record"
      :records="records"
      :pending="pending"
      @add="add"
    />
  </section>
</template>

<script setup lang="ts">
import { Avatar, Button, LoadingIndicator, TextInput } from "frappe-ui";
import { computed, onMounted, ref, toRef } from "vue";
import { __ } from "@/translation";
import AddAgentsDialog from "./AddAgentsDialog.vue";
import {
  type AgentHours,
  includesAgent,
  matchesSearch,
  type PendingAgents,
  useAgentsPage,
  type WorkingHoursRecord,
} from "./workingHours";

const props = defineProps<{
  record: string;
  records: WorkingHoursRecord[];
  /** The saved agents plus the pending changes. */
  count: number;
}>();
// changes wait here for the form's Save
const pending = defineModel<PendingAgents>("pending", { required: true });

const { resource, agents, search, hasMore, loadMore, reload } = useAgentsPage(
  toRef(props, "record"),
  true
);
// pending adds first, then the saved page without the pending removals
const rows = computed(() => [
  ...pending.value.added.filter((agent) => matchesSearch(agent, search.value)),
  ...agents.value.filter(
    (agent) => !includesAgent(pending.value.removed, agent)
  ),
]);
// with none, the empty state holds the only Add agents button and there is nothing to search
const hasAgents = computed(() =>
  Boolean(props.count > 0 || rows.value.length || search.value)
);
const showAdd = ref(false);

/** A pending removal is only undone; the rest wait as pending adds. */
function add(picked: AgentHours[]) {
  const { added, removed } = pending.value;
  pending.value = {
    added: [
      ...added,
      ...picked.filter((agent) => !includesAgent(removed, agent)),
    ],
    removed: removed.filter((agent) => !includesAgent(picked, agent)),
  };
}

/** A pending add is only undone; a saved agent waits as a pending removal. */
function remove(agent: AgentHours) {
  const { added, removed } = pending.value;
  pending.value = includesAgent(added, agent)
    ? { added: added.filter((item) => item.name !== agent.name), removed }
    : { added, removed: [...removed, agent] };
}

onMounted(reload);

defineExpose({ reload });
</script>
