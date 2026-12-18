<template>
  <section
    class="flex min-h-0 flex-1 flex-col gap-3"
    :aria-label="__('Agents')"
  >
    <p class="text-p-sm text-ink-gray-6">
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
    <div v-if="agents.length" class="-mx-2 min-h-0 overflow-y-auto">
      <template v-for="(agent, index) in agents" :key="agent.name">
        <div
          class="grid h-12 grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 rounded-4 px-2 hover:bg-surface-sidebar md:grid-cols-[auto_minmax(0,1fr)_minmax(0,1.4fr)_auto]"
        >
          <Avatar
            :image="agent.user_image"
            :label="agent.agent_name"
            size="md"
          />
          <span class="truncate text-base text-ink-gray-8">
            {{ agent.agent_name }}
          </span>
          <span class="hidden truncate text-sm text-ink-gray-5 md:block">
            {{ agent.email }}
          </span>
          <Button
            variant="ghost"
            icon="lucide-x"
            :aria-label="__('Remove {0}', [agent.agent_name])"
            @click="remove(agent)"
          />
        </div>
        <hr v-if="index < agents.length - 1" class="mx-2" />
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
                "No agents. Auto-assignment uses these hours only for agents you add here."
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
      @add="add"
    />
  </section>
</template>

<script setup lang="ts">
import { Avatar, Button, LoadingIndicator, TextInput, toast } from "frappe-ui";
import { computed, onMounted, ref, toRef } from "vue";
import { __ } from "@/translation";
import AddAgentsDialog from "./AddAgentsDialog.vue";
import {
  type AgentHours,
  updateAgents,
  useAgentCounts,
  useAgentsPage,
  type WorkingHoursRecord,
} from "./workingHours";

const props = defineProps<{
  record: string;
  records: WorkingHoursRecord[];
}>();

const { resource, agents, search, hasMore, loadMore, reload } = useAgentsPage(
  toRef(props, "record"),
  true
);
const agentCounts = useAgentCounts();
const total = computed(() => agentCounts.data?.[props.record] ?? 0);
// with none, the empty state holds the only Add agents button and there is nothing to search
const hasAgents = computed(() =>
  Boolean(total.value || agents.value.length || search.value)
);
const showAdd = ref(false);

/** Saves at once: the page holds only some of the agents, so a form Save could not tell what changed. */
async function change(changes: { add?: string[]; remove?: string[] }) {
  try {
    await updateAgents(props.record, changes);
    return true;
  } catch (error) {
    toast.error(error?.messages?.[0] || __("Could not update the agents."));
    return false;
  } finally {
    reload();
    agentCounts.reload();
  }
}

async function add(names: string[]) {
  if (!(await change({ add: names }))) return;
  toast.success(
    names.length === 1
      ? __("Added 1 agent.")
      : __("Added {0} agents.", [String(names.length)])
  );
}

async function remove(agent: AgentHours) {
  if (!(await change({ remove: [agent.name] }))) return;
  toast.success(__("Removed {0}.", [agent.agent_name]));
}

onMounted(reload);
</script>
