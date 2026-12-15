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
        class="size-2.5 shrink-0 rounded-1 border"
        :class="colorClass(record.color)"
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
    <Dropdown :options="options" align="start">
      <template #default>
        <button
          type="button"
          class="h-6 rounded-3 px-1.5 text-sm text-ink-gray-5 hover:bg-surface-gray-3 hover:text-ink-gray-8"
        >
          {{ model.length ? __("+ Add") : placeholder }}
        </button>
      </template>
      <template #item-prefix="{ item }">
        <span
          v-if="item.color"
          class="size-2.5 rounded-1 border"
          :class="colorClass(item.color)"
        />
      </template>
    </Dropdown>
  </div>
</template>

<script setup lang="ts">
import { Dropdown } from "frappe-ui";
import { computed } from "vue";
import { __ } from "@/translation";
import { colorClass, type WorkingHoursRecord } from "./workingHours";

const props = defineProps<{
  records: WorkingHoursRecord[];
  placeholder: string;
}>();
const model = defineModel<string[]>({ required: true });

// A link to a record the list has not loaded yet still shows, in gray.
const selected = computed(() =>
  model.value.map(
    (name) =>
      props.records.find((record) => record.name === name) || {
        name,
        color: "Gray",
      }
  )
);

const options = computed(() => {
  const rest = props.records.filter(
    (record) => !model.value.includes(record.name)
  );
  if (!rest.length) {
    return [{ label: __("No more working hours"), disabled: true }];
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
