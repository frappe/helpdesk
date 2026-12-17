<template>
  <section class="flex flex-col gap-3" :aria-label="__('Agents')">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex flex-col gap-1">
        <h2 class="text-md-semibold text-ink-gray-8">
          {{ __("Agents") }}
          <span class="font-normal text-ink-gray-5"
            >· {{ members.length }}</span
          >
        </h2>
        <p class="text-p-sm text-ink-gray-6">
          {{ __("Agents who work these hours.") }}
        </p>
      </div>
      <div class="flex w-full items-center justify-end gap-2 md:w-auto">
        <TextInput
          v-if="members.length"
          v-model="search"
          type="text"
          class="min-w-0 flex-1 md:w-52"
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
    </div>
    <div v-if="visible.length" class="-mx-2">
      <template
        v-for="(agent, index) in visible.slice(0, shown)"
        :key="agent.name"
      >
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
            @click="remove(agent.name)"
          />
        </div>
        <hr v-if="index < Math.min(shown, visible.length) - 1" class="mx-2" />
      </template>
    </div>
    <p
      v-else
      class="rounded-6 border border-dashed border-outline-gray-2 px-3 py-6 text-center text-p-sm text-ink-gray-5"
    >
      {{
        search
          ? __("No agent matches.")
          : __(
              "No agents. Auto-assignment uses these hours only for agents you add here."
            )
      }}
    </p>
    <div v-if="visible.length > shown">
      <Button :label="__('Load more')" @click="shown += PAGE_LENGTH" />
    </div>
    <AddAgentsDialog
      v-model:open="showAdd"
      :agents="agents"
      :members="members"
      :record="record"
      :records="records"
      @add="members = [...members, ...$event]"
    />
  </section>
</template>

<script setup lang="ts">
import { Avatar, Button, TextInput } from "frappe-ui";
import { computed, ref } from "vue";
import { __ } from "@/translation";
import AddAgentsDialog from "./AddAgentsDialog.vue";
import type { AgentHours, WorkingHoursRecord } from "./workingHours";

const PAGE_LENGTH = 10;

const props = defineProps<{
  agents: AgentHours[];
  record: string;
  records: WorkingHoursRecord[];
}>();
/** Names of the HD Agents linked to this record; saved with the record. */
const members = defineModel<string[]>({ required: true });

const search = ref("");
const shown = ref(PAGE_LENGTH);
const showAdd = ref(false);

const visible = computed(() => {
  const query = search.value.trim().toLowerCase();
  return props.agents.filter(
    (agent) =>
      members.value.includes(agent.name) &&
      (!query ||
        agent.agent_name.toLowerCase().includes(query) ||
        agent.email?.toLowerCase().includes(query))
  );
});

function remove(name: string) {
  members.value = members.value.filter((item) => item !== name);
}
</script>
