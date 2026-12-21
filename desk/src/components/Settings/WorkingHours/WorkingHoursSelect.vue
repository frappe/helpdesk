<template>
  <div
    class="flex min-h-7 flex-wrap items-center gap-1 rounded-4 bg-surface-gray-2 p-0.5"
    role="group"
  >
    <span
      v-for="record in selected"
      :key="record.name"
      class="inline-flex h-6 min-w-0 items-center gap-1.5 rounded-full border border-outline-gray-2 bg-surface-base ps-2 pe-1 text-sm text-ink-gray-7"
    >
      <span
        class="size-2 shrink-0 rounded-full"
        :class="dotClass(record.color)"
      />
      <span class="truncate">{{ record.name }}</span>
      <button
        type="button"
        class="inline-flex size-4 shrink-0 items-center justify-center rounded-full text-ink-gray-5 hover:bg-surface-gray-3 hover:text-ink-gray-8"
        :aria-label="__('Remove {0}', [record.name])"
        @click="remove(record.name)"
      >
        <span class="lucide-x size-3" aria-hidden="true" />
      </button>
    </span>
    <span
      v-if="emptyLabel && !model.length"
      class="px-1.5 text-sm text-ink-gray-6"
    >
      {{ emptyLabel }}
    </span>
    <Dropdown :options="options" align="start">
      <template #default="{ open }">
        <!-- empty with a placeholder: the trigger fills the field, like a select -->
        <button
          v-if="!model.length && placeholder"
          type="button"
          class="flex h-6 flex-1 items-center rounded-3 px-1.5 text-start text-sm text-ink-gray-5"
        >
          {{ placeholder }}
          <span
            class="ms-auto size-4 text-ink-gray-5"
            :class="open ? 'lucide-chevron-up' : 'lucide-chevron-down'"
            aria-hidden="true"
          />
        </button>
        <button
          v-else
          type="button"
          class="h-6 rounded-3 px-1.5 text-sm text-ink-gray-5 hover:bg-surface-gray-3 hover:text-ink-gray-8"
        >
          {{ __("+ Add") }}
        </button>
      </template>
      <template #item-prefix="{ item }">
        <span
          v-if="item.color"
          class="size-2 shrink-0 rounded-full"
          :class="dotClass(item.color)"
        />
        <span
          v-else-if="item.icon"
          class="size-4 text-ink-gray-6"
          :class="item.icon"
          aria-hidden="true"
        />
      </template>
    </Dropdown>
  </div>
</template>

<script setup lang="ts">
import { Dropdown } from "frappe-ui";
import { computed } from "vue";
import { __ } from "@/translation";
import { setActiveSettingsTab } from "../settingsModal";
import {
  activeWorkingHours,
  dotClass,
  type WorkingHoursRecord,
} from "./workingHours";

const props = defineProps<{
  // undefined until the list loads, so a failed load does not look like a site with none
  records?: WorkingHoursRecord[];
  placeholder?: string;
  // shown before "+ Add" while nothing is selected, e.g. "Any time"
  emptyLabel?: string;
}>();
const model = defineModel<string[]>({ required: true });

// A link to a record the list has not loaded yet still shows, in gray.
const selected = computed(() =>
  model.value.map(
    (name) =>
      props.records?.find((record) => record.name === name) || {
        name,
        color: "Gray",
      }
  )
);

const options = computed(() => {
  if (!props.records) {
    return [{ label: __("Working hours are not loaded yet."), disabled: true }];
  }
  const rest = props.records.filter(
    (record) => !model.value.includes(record.name)
  );
  if (!props.records.length) {
    return [
      {
        label: __("Create working hours"),
        icon: "lucide-plus",
        onClick: () =>
          setActiveSettingsTab(
            "Working Hours",
            () => (activeWorkingHours.value = "")
          ),
      },
    ];
  }
  if (!rest.length) {
    return [{ label: __("All working hours are selected."), disabled: true }];
  }
  return rest.map((record) => ({
    label: record.name,
    color: record.color,
    onClick: () => (model.value = [...model.value, record.name]),
  }));
});

function remove(name: string) {
  model.value = model.value.filter((item) => item !== name);
}
</script>
