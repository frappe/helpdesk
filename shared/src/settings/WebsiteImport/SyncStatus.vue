<template>
  <div
    v-if="isRunning"
    class="rounded-5 border border-outline-gray-2 px-5 py-4"
    aria-live="polite"
  >
    <div class="flex items-center justify-between gap-4 text-base">
      <span class="flex items-center gap-2.5 text-ink-gray-8">
        <LoadingIndicator class="size-4" />
        {{ progressLabel }}
      </span>
      <span class="text-sm tabular-nums text-ink-gray-5">
        {{ source.pages_crawled }} / {{ pagesToRead(source) }}
        <template v-if="source.pages_failed">
          · {{ __("{0} unreadable", [source.pages_failed]) }}
        </template>
      </span>
    </div>
    <Progress
      class="mt-3.5"
      :value="(100 * source.pages_crawled) / pagesToRead(source)"
    />
  </div>

  <Alert v-else-if="source.error" theme="red" :title="source.error" />
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { Alert, LoadingIndicator, Progress } from "frappe-ui";
import { computed } from "vue";
import { pagesToRead, type Source } from "./websiteImport";

/** A running crawl's progress, or why the last one could not read the site. */
const props = defineProps<{
  source: Source;
  isRunning: boolean;
  cancelling: boolean;
}>();

const progressLabel = computed(() => {
  const { status, pages_crawled: read } = props.source;
  const limit = pagesToRead(props.source);
  if (props.cancelling) return __("Finishing this batch");
  if (status === "Queued") return __("Preparing for import");
  if (!read) return __("Looking for pages");
  if (read >= limit * 0.9) return __("Almost done");
  if (read >= limit * 0.5) return __("Halfway there");
  return __("Reading pages");
});
</script>
