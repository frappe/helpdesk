<template>
  <div
    v-if="!stats.data"
    class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
  >
    <ErrorMessage v-if="stats.error" :message="stats.error" />
    <LoadingIndicator v-else class="w-4" />
  </div>
  <div v-else class="flex flex-col gap-6" data-testid="summary-feedback">
    <div class="flex items-center justify-between gap-3">
      <span class="text-sm text-ink-gray-6">{{ __("Last 7 days") }}</span>
      <Button
        :label="__('Edit instructions')"
        icon-left="lucide-pencil"
        @click="emit('edit-instructions')"
      />
    </div>

    <p
      v-if="!stats.data.rated"
      class="px-3 py-10 text-center text-p-sm text-ink-gray-5"
    >
      {{ __("No ratings in the last 7 days.") }}
    </p>
    <template v-else>
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div
          v-for="tile in tiles"
          :key="tile.label"
          class="flex flex-col gap-1.5 rounded-6 border border-outline-gray-2 px-4 py-3.5"
        >
          <span class="text-sm text-ink-gray-5">{{ tile.label }}</span>
          <span class="text-3xl-semibold text-ink-gray-9 tabular-nums">
            {{ tile.value }}
          </span>
          <span class="text-xs text-ink-gray-5">{{ tile.hint }}</span>
        </div>
      </div>

      <section class="flex flex-col gap-2">
        <h2 class="text-base-semibold text-ink-gray-8">
          {{ __("Why summaries got 👎") }}
        </h2>
        <ul class="flex flex-col">
          <li
            v-for="bar in bars"
            :key="bar.label"
            class="flex items-center gap-3 py-1.5"
          >
            <span class="w-32 shrink-0 text-sm text-ink-gray-8 sm:w-40">
              {{ bar.label }}
            </span>
            <span
              class="h-2 flex-1 overflow-hidden rounded-full bg-surface-gray-2"
              aria-hidden="true"
            >
              <span
                class="block h-full rounded-full bg-surface-gray-7"
                :style="{ width: `${bar.percent}%` }"
              />
            </span>
            <span class="w-8 text-end text-sm text-ink-gray-6 tabular-nums">
              {{ bar.count }}
            </span>
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  Button,
  createResource,
  ErrorMessage,
  LoadingIndicator,
} from "frappe-ui";
import { computed } from "vue";

type Stats = {
  summaries: number;
  rated: number;
  up: number;
  down: number;
  down_with_reason: number;
  reasons: Record<string, number>;
  no_reason: number;
};

const emit = defineEmits<{ "edit-instructions": [] }>();

// keys match REASONS in helpdesk/ai/summary/api.py
const REASONS = [
  { key: "Wrong facts", label: __("Wrong facts") },
  { key: "Missed something", label: __("Missed something") },
  { key: "Too long", label: __("Too long") },
  { key: "Unclear", label: __("Unclear") },
];

// the Summarizer keeps its runs 7 days (RETENTION_DAYS in helpdesk/ai/summary/prompt.py)
const stats = createResource<Stats>({
  url: "helpdesk.ai.summary.api.get_stats",
  method: "GET",
  auto: true,
});

const percent = (part: number, whole: number) =>
  `${whole ? Math.round((part / whole) * 100) : 0}%`;

const tiles = computed(() => {
  const s = stats.data as Stats;
  return [
    {
      label: __("Helpful"),
      value: percent(s.up, s.rated),
      hint: __("👍 on {0} of {1} ratings", [s.up, s.rated]),
    },
    {
      label: __("👎 ratings"),
      value: String(s.down),
      hint: __("{0} with a reason or a note", [s.down_with_reason]),
    },
    {
      label: __("Rated"),
      value: percent(s.rated, s.summaries),
      hint: __("{0} of {1} summaries", [s.rated, s.summaries]),
    },
  ];
});

const bars = computed(() => {
  const s = stats.data as Stats;
  const rows = [
    ...REASONS.map((r) => ({ label: r.label, count: s.reasons[r.key] ?? 0 })),
    { label: __("No reason given"), count: s.no_reason },
  ];
  const most = Math.max(1, ...rows.map((r) => r.count));
  return rows.map((r) => ({ ...r, percent: (r.count / most) * 100 }));
});
</script>
