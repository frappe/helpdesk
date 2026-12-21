<template>
  <div class="flex min-h-11 items-center gap-2 py-2 pe-2 ps-4 text-base">
    <span class="size-4 shrink-0" :class="icon" aria-hidden="true" />
    <span class="min-w-0 text-ink-gray-8">{{ text }}</span>
    <div class="ms-auto flex shrink-0 items-center gap-1">
      <Button
        v-if="action"
        :label="action.label"
        :loading="isSyncing"
        @click="action.onClick"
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
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import { countLabel } from "@helpdesk/shared/utils";
import { Button, toast } from "frappe-ui";
import { computed, ref } from "vue";
import { draftsReadyText } from "./importDisplay";
import RaiseLimitDialog from "./RaiseLimitDialog.vue";
import type { WebsiteImport } from "./websiteImportState";

/** How an import ended, and the way to go on from there. */
const props = defineProps<{
  current: WebsiteImport;
  onSync: (resume: boolean) => Promise<void>;
  onRaiseLimit: (limit: number) => Promise<void>;
}>();
const emit = defineEmits<{ dismiss: [] }>();

const isRaisingLimit = ref(false);
const isSyncing = ref(false);
const isFailed = computed(() => props.current.status === "Failed");

const icon = computed(() => {
  if (isFailed.value) return "lucide-circle-alert text-ink-red-5";
  return props.current.drafts_created
    ? "lucide-circle-check text-ink-green-6"
    : "lucide-info text-ink-gray-6";
});

const text = computed(() => {
  const { status, error, stopped_reason: reason, before } = props.current;
  const failed = props.current.pages_failed;
  if (error) return error;
  return [
    draftsReadyText(props.current),
    failedText(failed),
    status === "Stopped" ? stoppedText(reason) : "",
    status === "Completed" && before && !failed ? allReadText() : "",
  ]
    .filter(Boolean)
    .join(", ");
});

const action = computed(() => {
  if (isFailed.value)
    return { label: __("Try again"), onClick: () => sync(false) };
  const reason = props.current.stopped_reason;
  if (reason === "page_limit")
    return {
      label: __("Read more pages"),
      onClick: () => (isRaisingLimit.value = true),
    };
  if (reason === "time_limit")
    return { label: __("Continue"), onClick: () => sync(true) };
  return { label: __("Sync now"), onClick: () => sync(false) };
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

function failedText(failed?: number): string {
  if (!failed) return "";
  return countLabel(
    failed,
    __("1 page couldn't be read"),
    __("{0} pages couldn't be read")
  );
}

function stoppedText(reason?: string): string {
  if (reason === "cancelled") return __("stopped");
  if (reason === "time_limit") return __("stopped at the time limit");
  const { pages_crawled: read, pages_found: found = 0 } = props.current;
  return found > (read ?? 0)
    ? __("{0} of about {1} pages read", [read, found])
    : __("stopped at the {0}-page limit", [read]);
}

function allReadText(): string {
  return __("all {0} pages read", [props.current.pages_crawled]);
}
</script>
