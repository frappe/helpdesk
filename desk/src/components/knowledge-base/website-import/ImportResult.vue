<template>
  <div class="flex min-h-11 items-center gap-2.5 py-2 pe-2 ps-3">
    <span class="size-4 shrink-0" :class="icon" aria-hidden="true" />
    <div class="flex min-w-0 flex-1 flex-wrap gap-x-2 gap-y-1 leading-5">
      <span class="text-ink-gray-8">{{ title }}</span>
      <template v-for="detail in details" :key="detail.text">
        <span class="text-ink-gray-5" aria-hidden="true">·</span>
        <span :class="detail.color">{{ detail.text }}</span>
      </template>
    </div>
    <div class="flex shrink-0 items-center gap-1">
      <Button
        v-if="action"
        :label="action.label"
        :loading="isSyncing"
        @click="action.onClick"
      />
      <Button
        v-if="hasFailedPages"
        variant="ghost"
        :icon="isOpen ? 'lucide-chevron-up' : 'lucide-chevron-down'"
        :aria-label="isOpen ? __('Hide these pages') : __('Show these pages')"
        :aria-expanded="isOpen"
        @click="isOpen = !isOpen"
      />
      <Button
        variant="ghost"
        icon="lucide-x"
        :aria-label="__('Dismiss')"
        @click="emit('dismiss')"
      />
    </div>
    <RaiseLimitDialog
      v-model="isRaisingLimit"
      :pages-read="current.pages_crawled ?? 0"
      :pages-found="current.pages_found"
      :on-raise="onRaiseLimit"
    />
  </div>
  <ImportFailedPages
    v-if="hasFailedPages && isOpen"
    :source="current.name"
    @retried="emit('retried')"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import { Button, toast } from "frappe-ui";
import { computed, ref } from "vue";
import { newDraftsText } from "./importDisplay";
import ImportFailedPages from "./ImportFailedPages.vue";
import RaiseLimitDialog from "./RaiseLimitDialog.vue";
import type { WebsiteImport } from "./websiteImportState";

const props = defineProps<{
  current: WebsiteImport;
  onSync: (resume: boolean) => Promise<void>;
  onRaiseLimit: (limit: number) => Promise<void>;
}>();
const emit = defineEmits<{ dismiss: []; retried: [] }>();

const CONTINUES = ["time_limit", "cancelled", "rate_limited"];

const isRaisingLimit = ref(false);
const isSyncing = ref(false);
const isOpen = ref(false);
const isFailed = computed(() => props.current.status === "Failed");
const hasFailedPages = computed(
  () => !isFailed.value && Boolean(props.current.pages_failed)
);

const icon = computed(() => {
  const { drafts_created: drafts, pages_failed: failed } = props.current;
  if (isFailed.value) return "lucide-triangle-alert text-ink-red-5";
  if (drafts) return "lucide-circle-check text-ink-green-6";
  return failed
    ? "lucide-triangle-alert text-ink-amber-6"
    : "lucide-info text-ink-gray-8";
});

const title = computed(
  () => props.current.error || newDraftsText(props.current)
);

const details = computed(() => {
  const { error, status, pages_failed: failed } = props.current;
  if (error) return [];
  return [
    {
      text: failed ? __("{0} couldn't be read", [failed]) : "",
      color: "text-ink-amber-6",
    },
    {
      text: status === "Stopped" ? stoppedText() : "",
      color: "text-ink-gray-5",
    },
  ].filter((detail) => detail.text);
});

// as the server's `can_resume`: stopped early, with pages left to read
const canContinue = computed(() => {
  const { stopped_reason, pages_crawled = 0, page_limit = 0 } = props.current;
  return CONTINUES.includes(stopped_reason ?? "") && pages_crawled < page_limit;
});

/** Only what an import that did not finish needs. One that finished was just synced. */
const action = computed(() => {
  if (props.current.stopped_reason === "page_limit")
    return {
      label: __("Continue"),
      onClick: () => (isRaisingLimit.value = true),
    };
  if (canContinue.value)
    return { label: __("Continue"), onClick: () => sync(true) };
  if (isFailed.value || props.current.error)
    return { label: __("Try again"), onClick: () => sync(false) };
  return null;
});

async function sync(resume: boolean) {
  isSyncing.value = true;
  try {
    await props.onSync(resume);
  } catch (error) {
    toast.error(getErrorMessage(error));
  } finally {
    isSyncing.value = false;
  }
}

function stoppedText(): string {
  const { stopped_reason: reason, pages_crawled: read = 0 } = props.current;
  if (reason === "cancelled") return __("Stopped");
  if (reason === "time_limit") return __("Time limit reached");
  const found = props.current.pages_found ?? 0;
  return found > read
    ? __("{0} of {1} pages read", [read, found])
    : __("Page limit reached");
}
</script>
