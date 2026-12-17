<template>
  <div ref="root" class="min-w-0" role="group" :aria-label="label">
    <!-- manual: the Tooltip drops attrs, so reka's click trigger cannot wire the button -->
    <Popover
      v-model:open="open"
      trigger="manual"
      align="start"
      :reference="root"
    >
      <template #trigger>
        <button
          type="button"
          class="flex max-w-full rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
          :aria-label="buttonLabel"
          :aria-expanded="open"
          aria-haspopup="dialog"
          @click="open = !open"
        >
          <WorkingHoursTags
            :names="model"
            :records="records"
            :disabled="open"
          />
        </button>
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
import { colorToken } from "@framework/ui/Tag";
import { Checkbox, Popover } from "frappe-ui";
import { computed, ref } from "vue";
import { __ } from "@/translation";
import { setActiveSettingsTab } from "../settingsModal";
import { activeWorkingHours, type WorkingHoursRecord } from "./workingHours";
import WorkingHoursTags from "./WorkingHoursTags.vue";

const props = defineProps<{
  records: WorkingHoursRecord[];
  label: string;
}>();
const model = defineModel<string[]>({ required: true });
const open = ref(false);
const root = ref<HTMLElement>();
const buttonLabel = computed(() =>
  model.value.length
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
