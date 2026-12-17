<template>
  <Tooltip :disabled="disabled">
    <!-- $attrs go on the trigger: the Tooltip drops them -->
    <component
      :is="as || 'span'"
      class="flex min-w-0 max-w-full items-center gap-1.5"
      v-bind="$attrs"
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
    </component>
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

<script setup lang="ts">
import { colorToken, Tag } from "@framework/ui/Tag";
import { Badge, Tooltip } from "frappe-ui";
import { computed } from "vue";
import { __ } from "@/translation";
import { summarizeHours, type WorkingHoursRecord } from "./workingHours";

defineOptions({ inheritAttrs: false });

const props = defineProps<{
  names: string[];
  records: WorkingHoursRecord[];
  /** The trigger element; "button" when the chips open an editor. */
  as?: string;
  disabled?: boolean;
}>();

// A link to a record the list has not loaded yet still shows, in gray.
const selected = computed(() =>
  props.names.map(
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
</script>
