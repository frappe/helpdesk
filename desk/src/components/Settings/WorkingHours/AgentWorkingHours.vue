<template>
  <div class="min-w-0" role="group" :aria-label="label">
    <!-- manual: the Tooltip drops attrs, so reka's click trigger cannot wire the button -->
    <Popover
      v-model:open="open"
      trigger="manual"
      align="start"
      :reference="trigger"
    >
      <template #trigger>
        <Tooltip :disabled="open">
          <button
            ref="trigger"
            type="button"
            class="flex max-w-full items-center gap-1.5 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
            :aria-label="buttonLabel"
            :aria-expanded="open"
            aria-haspopup="dialog"
            @click="open = !open"
          >
            <Tag v-if="!selected.length" :label="__('Any time')" color="Gray" />
            <Tag
              v-for="record in chips"
              v-else
              :key="record.name"
              :label="record.name"
              :color="record.color"
            />
            <Badge
              v-if="selected.length > 2"
              theme="gray"
              variant="outline"
              size="lg"
              class="shrink-0 text-ink-gray-7"
              :label="`+${selected.length - 1}`"
            />
          </button>
          <template #content>
            <p v-if="!selected.length" class="max-w-56 py-0.5">
              {{ __("No working hours. Gets tickets at any hour.") }}
            </p>
            <ul v-else class="flex flex-col gap-1 py-0.5">
              <li
                v-for="record in selected"
                :key="record.name"
                class="flex items-center gap-1.5"
              >
                <span
                  class="size-1.5 shrink-0 rounded-full"
                  :class="colorToken(record.color)"
                />
                <span>{{ record.name }}</span>
                <span class="opacity-70">
                  {{ summarizeHours(record.hours).join(", ") }}
                </span>
              </li>
            </ul>
          </template>
        </Tooltip>
      </template>
      <template #default>
        <div class="max-h-80 min-w-52 max-w-80 overflow-y-auto p-1">
          <Checkbox
            v-for="record in records"
            :key="record.name"
            padded
            :model-value="model.includes(record.name)"
            @update:model-value="toggle(record.name, $event)"
          >
            <template #label>
              <span class="flex min-w-0 items-center gap-1.5">
                <span
                  class="size-2 shrink-0 rounded-full"
                  :class="colorToken(record.color)"
                />
                <span class="truncate">{{ record.name }}</span>
              </span>
            </template>
          </Checkbox>
          <hr v-if="records.length" class="my-1" />
          <button
            type="button"
            class="flex h-7 w-full items-center gap-2 rounded-4 px-1.5 text-base text-ink-gray-7 hover:bg-surface-gray-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
            @click="createWorkingHours"
          >
            <span
              class="lucide-plus size-4 text-ink-gray-6"
              aria-hidden="true"
            />
            {{ __("New working hours") }}
          </button>
        </div>
      </template>
    </Popover>
  </div>
</template>

<script setup lang="ts">
import { colorToken, Tag } from "@framework/ui/Tag";
import { Badge, Checkbox, Popover, Tooltip } from "frappe-ui";
import { computed, ref } from "vue";
import { __ } from "@/translation";
import { setActiveSettingsTab } from "../settingsModal";
import {
  activeWorkingHours,
  summarizeHours,
  type WorkingHoursRecord,
} from "./workingHours";

const props = defineProps<{
  records: WorkingHoursRecord[];
  label: string;
}>();
const model = defineModel<string[]>({ required: true });
const open = ref(false);
const trigger = ref<HTMLElement>();

// A link to a record the list has not loaded yet still shows, in gray.
const selected = computed(() =>
  model.value.map(
    (name) =>
      props.records.find((record) => record.name === name) || {
        name,
        color: "Gray",
        hours: [],
      }
  )
);
// At most 2 chips: two names, or the first name and "+n".
const chips = computed(() =>
  selected.value.slice(0, selected.value.length > 2 ? 1 : 2)
);
const buttonLabel = computed(() =>
  selected.value.length
    ? `${props.label}: ${model.value.join(", ")}`
    : `${props.label}: ${__("Any time")}`
);

function toggle(name: string, checked: boolean) {
  model.value = checked
    ? [...model.value, name]
    : model.value.filter((item) => item !== name);
}

function createWorkingHours() {
  open.value = false;
  setActiveSettingsTab("Working Hours", () => (activeWorkingHours.value = ""));
}
</script>
