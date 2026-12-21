<template>
  <ol>
    <template v-for="(step, index) in steps" :key="step.label">
      <li
        v-if="index"
        class="my-1 ms-[0.5625rem] h-5 border-s transition-colors duration-500"
        :class="
          step.state === 'pending'
            ? 'border-outline-gray-2'
            : 'border-outline-gray-4'
        "
        aria-hidden="true"
      />
      <li
        class="flex items-center gap-2.5 text-base"
        :aria-current="step.state === 'active' ? 'step' : undefined"
      >
        <span
          class="grid size-5 shrink-0 place-items-center rounded-full text-xs tabular-nums transition-colors duration-500"
          :class="DISC[step.state]"
        >
          <span
            v-if="step.state === 'done'"
            class="lucide-check size-3"
            aria-hidden="true"
          />
          <template v-else>{{ index + 1 }}</template>
        </span>
        <span
          class="transition-colors duration-500"
          :class="
            step.state === 'pending' ? 'text-ink-gray-5' : 'text-ink-gray-8'
          "
        >
          {{ step.label }}
        </span>
        <span class="ms-auto text-sm tabular-nums text-ink-gray-5">
          {{ step.result }}
        </span>
      </li>
    </template>
  </ol>
</template>

<script setup lang="ts">
import type { Step, StepState } from "./importDisplay";

defineProps<{ steps: Step[] }>();

/** Done is a quiet gray tick, the running step a solid disc with its number. */
const DISC: Record<StepState, string> = {
  done: "bg-surface-gray-2 text-ink-gray-6",
  active: "bg-surface-gray-10 text-ink-base",
  pending: "border border-outline-gray-3 text-ink-gray-5",
};
</script>
