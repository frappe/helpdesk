<template>
  <Dialog v-model:open="open" :title="__('Add agents')" size="lg">
    <template #default>
      <div class="flex flex-col gap-3">
        <TextInput
          v-model="search"
          type="text"
          :placeholder="__('Search by name or email')"
          :aria-label="__('Search agents')"
        >
          <template #prefix>
            <span class="lucide-search size-4" aria-hidden="true" />
          </template>
        </TextInput>
        <div
          v-if="choices.length || hasMore"
          class="-mx-2 flex max-h-[50vh] flex-col overflow-y-auto"
        >
          <label
            v-for="agent in choices"
            :key="agent.name"
            class="flex min-h-14 cursor-pointer items-center gap-x-2.5 rounded-4 px-2 py-2 hover:bg-surface-gray-2"
          >
            <Checkbox
              :model-value="includesAgent(picked, agent)"
              @update:model-value="toggle(agent, $event)"
            />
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
            <WorkingHoursTags
              class="max-w-[45%] shrink-0 justify-end"
              :names="recordsOf(agent)"
              :records="records"
            />
          </label>
          <div v-if="hasMore" class="px-2 pt-3">
            <Button
              :label="__('Load more')"
              :loading="resource.loading"
              @click="loadMore"
            />
          </div>
        </div>
        <div v-else-if="resource.loading" class="flex justify-center py-4">
          <LoadingIndicator class="w-4" />
        </div>
        <p v-else class="py-4 text-center text-p-sm text-ink-gray-5">
          {{ __("No agent matches.") }}
        </p>
      </div>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button :label="__('Cancel')" @click="open = false" />
        <Button
          variant="solid"
          :label="addLabel"
          :disabled="!picked.length"
          @click="add"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import {
  Avatar,
  Button,
  Checkbox,
  Dialog,
  LoadingIndicator,
  TextInput,
} from "frappe-ui";
import { computed, ref, toRef, watch } from "vue";
import { __ } from "@/translation";
import {
  type AgentHours,
  includesAgent,
  matchesSearch,
  type PendingAgents,
  recordsOf,
  useAgentsPage,
  type WorkingHoursRecord,
} from "./workingHours";
import WorkingHoursTags from "./WorkingHoursTags.vue";

const props = defineProps<{
  record: string;
  records: WorkingHoursRecord[];
  pending: PendingAgents;
}>();
const emit = defineEmits<{ add: [agents: AgentHours[]] }>();
const open = defineModel<boolean>("open", { required: true });

// Agents not on these hours yet, searched on the server.
const { resource, agents, search, hasMore, loadMore, reload } = useAgentsPage(
  toRef(props, "record"),
  false
);
// pending removals can come back; pending adds are on the tab already
const choices = computed(() => [
  ...props.pending.removed.filter((agent) =>
    matchesSearch(agent, search.value)
  ),
  ...agents.value.filter((agent) => !includesAgent(props.pending.added, agent)),
]);
const picked = ref<AgentHours[]>([]);

const addLabel = computed(() =>
  picked.value.length === 1
    ? __("Add 1 agent")
    : __("Add {0} agents", [String(picked.value.length || "")])
);

function toggle(agent: AgentHours, checked: boolean) {
  picked.value = checked
    ? [...picked.value, agent]
    : picked.value.filter((item) => item.name !== agent.name);
}

function add() {
  emit("add", picked.value);
  open.value = false;
}

watch(open, (isOpen) => {
  if (!isOpen) return;
  picked.value = [];
  // an empty search already loads the first page; a cleared one reloads in its watcher
  if (search.value) search.value = "";
  else reload();
});
</script>
