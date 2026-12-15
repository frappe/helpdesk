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
        <div v-if="candidates.length" class="-mx-2 flex flex-col">
          <label
            v-for="agent in candidates.slice(0, shown)"
            :key="agent.name"
            class="flex min-h-12 cursor-pointer items-center gap-3 rounded-4 px-2 py-1.5 hover:bg-surface-gray-2"
          >
            <Checkbox
              :model-value="picked.includes(agent.name)"
              @update:model-value="toggle(agent.name, $event)"
            />
            <Avatar
              :image="agent.user_image"
              :label="agent.agent_name"
              size="md"
            />
            <span class="flex min-w-0 flex-1 flex-col">
              <span class="truncate text-base text-ink-gray-8">
                {{ agent.agent_name }}
              </span>
              <span class="truncate text-sm text-ink-gray-5">
                {{ agent.email }}
              </span>
            </span>
            <span class="flex max-w-[45%] flex-wrap justify-end gap-1">
              <span
                v-for="record in recordsOf(agent)"
                :key="record"
                class="truncate rounded-3 border px-1.5 text-xs leading-5"
                :class="colorClass(colorOf(record))"
              >
                {{ record }}
              </span>
              <span
                v-if="!recordsOf(agent).length"
                class="rounded-3 border border-outline-gray-2 px-1.5 text-xs leading-5 text-ink-gray-6"
              >
                {{ __("Any time") }}
              </span>
            </span>
          </label>
        </div>
        <p v-else class="py-4 text-center text-p-sm text-ink-gray-5">
          {{ __("No agent matches.") }}
        </p>
        <div v-if="candidates.length > shown">
          <Button :label="__('Load more')" @click="shown += PAGE_LENGTH" />
        </div>
      </div>
    </template>
    <template #actions>
      <div class="flex flex-col gap-3">
        <Alert
          v-if="note"
          :title="note"
          :description="__('They keep those hours.')"
        />
        <div class="flex justify-end gap-2">
          <Button :label="__('Cancel')" @click="open = false" />
          <Button
            variant="solid"
            :label="addLabel"
            :disabled="!picked.length"
            @click="add"
          />
        </div>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { Alert, Avatar, Button, Checkbox, Dialog, TextInput } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { __ } from "@/translation";
import {
  type AgentHours,
  colorClass,
  recordsOf,
  type WorkingHoursRecord,
} from "./workingHours";

const PAGE_LENGTH = 10;

const props = defineProps<{
  agents: AgentHours[];
  members: string[];
  record: string;
  records: WorkingHoursRecord[];
}>();
const emit = defineEmits<{ add: [names: string[]] }>();
const open = defineModel<boolean>("open", { required: true });

const search = ref("");
const picked = ref<string[]>([]);
const shown = ref(PAGE_LENGTH);

const candidates = computed(() => {
  const query = search.value.trim().toLowerCase();
  return props.agents.filter(
    (agent) =>
      !props.members.includes(agent.name) &&
      (!query ||
        agent.agent_name.toLowerCase().includes(query) ||
        agent.email?.toLowerCase().includes(query))
  );
});

/** e.g. "Ravi is also on Evening."; the alert adds "They keep those hours." */
const note = computed(() => {
  const lines = picked.value.flatMap((name) => {
    const agent = props.agents.find((item) => item.name === name);
    const others = agent
      ? recordsOf(agent).filter((record) => record !== props.record)
      : [];
    if (!others.length) return [];
    return __("{0} is also on {1}.", [
      agent!.agent_name,
      others.join(__(" and ")),
    ]);
  });
  return lines.join(" ");
});

const addLabel = computed(() =>
  picked.value.length === 1
    ? __("Add 1 agent")
    : __("Add {0} agents", [String(picked.value.length || "")])
);

const colorOf = (record: string) =>
  props.records.find((item) => item.name === record)?.color ?? "Gray";

function toggle(name: string, checked: boolean) {
  picked.value = checked
    ? [...picked.value, name]
    : picked.value.filter((item) => item !== name);
}

function add() {
  emit("add", picked.value);
  open.value = false;
}

watch(open, (isOpen) => {
  if (!isOpen) return;
  search.value = "";
  picked.value = [];
  shown.value = PAGE_LENGTH;
});
</script>
