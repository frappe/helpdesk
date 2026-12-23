<template>
  <div class="flex min-h-11 items-center gap-2.5 py-2 pe-2 ps-3">
    <span class="size-4 shrink-0" :class="icon" aria-hidden="true" />
    <div class="flex min-w-0 flex-1 flex-wrap gap-x-2 gap-y-1 leading-5">
      <span class="text-ink-gray-8">{{ title }}</span>
      <template v-for="detail in details" :key="detail">
        <span class="text-ink-gray-5" aria-hidden="true">·</span>
        <span class="text-ink-amber-6">{{ detail }}</span>
      </template>
    </div>
    <div class="flex shrink-0 items-center gap-1">
      <Button
        v-if="action"
        :icon-left="action.icon"
        :label="action.label"
        :loading="isSyncing"
        @click="action.onClick"
      />
      <Button
        v-if="hasDetails"
        variant="ghost"
        :icon="isOpen ? 'lucide-chevron-up' : 'lucide-chevron-down'"
        :aria-label="isOpen ? __('Hide details') : __('Show details')"
        :aria-expanded="isOpen"
        @click="isOpen = !isOpen"
      />
      <Button
        variant="ghost"
        icon="lucide-x"
        :aria-label="__('Close')"
        @click="emit('dismiss')"
      />
    </div>
    <RaiseLimitDialog
      v-model="isRaisingLimit"
      :pages-read="current.pages_crawled ?? 0"
      :pages-found="current.pages_found"
      :on-raise="() => onSync(true)"
    />
  </div>
  <template v-if="isOpen && hasDetails">
    <ImportFailedPages
      v-if="hasFailedPages"
      :article-import="current.name"
      @retried="emit('retried')"
    />
    <div
      class="flex h-11 items-center justify-between gap-3 border-t border-outline-gray-1 pe-2 ps-3"
    >
      <span class="tabular-nums text-ink-gray-6">{{ readText }}</span>
      <Button
        v-if="isPaused(current)"
        theme="red"
        icon-left="lucide-trash-2"
        :label="__('Cancel import')"
        @click="confirmCancel"
      />
    </div>
  </template>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import { countLabel } from "@helpdesk/shared/utils";
import { Button, call, dialog, toast } from "frappe-ui";
import { computed, ref } from "vue";
import {
  isPaused,
  newDraftsText,
} from "@helpdesk/shared/settings/ArticleImport/articleImport";
import ImportFailedPages from "./ImportFailedPages.vue";
import RaiseLimitDialog from "./RaiseLimitDialog.vue";
import type { CurrentImport } from "./articleImportState";

const props = defineProps<{
  current: CurrentImport;
  onSync: (resume: boolean) => Promise<void>;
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

const hasDetails = computed(
  () =>
    !props.current.error && (hasFailedPages.value || Boolean(stoppedText.value))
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
  const { error, pages_failed: failed } = props.current;
  if (error) return [];
  const unread = failed
    ? countLabel(
        failed,
        __("1 page couldn't be read"),
        __("{0} pages couldn't be read")
      )
    : "";
  return [unread, stoppedText.value].filter(Boolean);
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
      icon: "lucide-file-plus",
      label: __("Read more pages"),
      onClick: () => (isRaisingLimit.value = true),
    };
  if (canContinue.value)
    return {
      icon: "lucide-play",
      label: __("Resume"),
      onClick: () => sync(true),
    };
  if (isFailed.value || props.current.error)
    return {
      icon: "lucide-refresh-cw",
      label: __("Retry"),
      onClick: () => sync(false),
    };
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

function confirmCancel() {
  dialog.danger({
    title: __("Cancel this import"),
    message: __(
      "All progress will be lost if the import is cancelled. Once done you will have to start the process again."
    ),
    confirmLabel: __("Cancel"),
    cancelLabel: __("Keep it"),
    onConfirm: cancelImport,
  });
}

async function cancelImport() {
  await call("helpdesk.api.article_import.discard_sync", {
    article_import: props.current.name,
  });
  emit("dismiss");
}

const readText = computed(() => {
  const { pages_crawled: read = 0, pages_found: found = 0 } = props.current;
  return found > read
    ? __("{0} of {1} pages read", [read, found])
    : countLabel(read, __("1 page read"), __("{0} pages read"));
});

const stoppedText = computed(() => {
  const { status, stopped_reason: reason } = props.current;
  if (status !== "Stopped") return "";
  if (reason === "time_limit") return __("Time limit reached");
  return reason === "page_limit" ? __("Page limit reached") : __("Paused");
});
</script>
