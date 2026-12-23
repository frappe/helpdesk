<template>
  <ol class="text-base">
    <li
      v-for="row in rows"
      :key="row.label"
      class="flex h-8 items-center gap-2.5"
      :aria-current="row.isActive ? 'step' : undefined"
    >
      <span class="grid size-4 shrink-0 place-items-center">
        <LoadingIndicator
          v-if="row.isActive"
          class="size-3.5 text-ink-gray-7"
        />
        <span
          v-else
          class="size-3.5"
          :class="
            row.isDone
              ? 'lucide-check text-ink-gray-6'
              : 'lucide-circle text-ink-gray-4'
          "
          aria-hidden="true"
        />
      </span>
      <span
        class="shrink-0"
        :class="
          row.isDone || row.isActive ? 'text-ink-gray-8' : 'text-ink-gray-5'
        "
      >
        {{ row.label }}
      </span>
    </li>
  </ol>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { LoadingIndicator } from "frappe-ui";
import { computed } from "vue";

const props = defineProps<{ phase: number }>();

const rows = computed(() =>
  [__("Find pages"), __("Read pages"), __("Create drafts")].map(
    (label, index) => ({
      label,
      isDone: index < props.phase,
      isActive: index === props.phase,
    })
  )
);
</script>
