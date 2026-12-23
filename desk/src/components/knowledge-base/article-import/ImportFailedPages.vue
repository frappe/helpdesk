<template>
  <ScrollArea class="border-t border-outline-gray-1" viewport-class="max-h-48">
    <ul class="py-1">
      <li v-if="!pages.data" class="flex h-9 items-center ps-3">
        <LoadingIndicator class="size-4 text-ink-gray-5" />
      </li>
      <li
        v-else-if="!failed.length"
        class="flex h-9 items-center ps-3 text-ink-gray-5"
      >
        {{ __("All pages are read") }}
      </li>
      <li
        v-for="page in failed"
        :key="page.name"
        class="flex h-9 items-center gap-2.5 pe-2 ps-3"
      >
        <span
          class="lucide-search-x size-4 shrink-0 text-ink-gray-6"
          aria-hidden="true"
        />
        <span class="max-w-[60%] truncate text-ink-gray-8" :title="page.url">
          {{ page.title || urlPath(page.url) }}
        </span>
        <span
          class="min-w-0 flex-1 truncate text-ink-gray-5"
          :title="noRetryReason(page.error)"
        >
          {{ errorText(page.error) }}
        </span>
        <Button
          v-if="!noRetryReason(page.error)"
          variant="ghost"
          icon="lucide-refresh-cw"
          :tooltip="__('Retry')"
          :aria-label="__('Retry')"
          :loading="retrying === page.name"
          :disabled="isBusy"
          @click="retry(page)"
        />
        <Button
          variant="ghost"
          :label="__('Skip')"
          :tooltip="__('Leave this page out of later syncs')"
          :loading="skipping === page.name"
          :disabled="isBusy"
          @click="skip(page)"
        />
      </li>
    </ul>
  </ScrollArea>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  errorText,
  noRetryReason,
  type Page,
  retryPage,
  urlPath,
} from "@helpdesk/shared/settings/ArticleImport/articleImport";
import { runAction } from "@helpdesk/shared/utils";
import {
  Button,
  call,
  createResource,
  LoadingIndicator,
  ScrollArea,
} from "frappe-ui";
import { computed, ref } from "vue";

const props = defineProps<{ articleImport: string }>();
const emit = defineEmits<{ retried: [] }>();

const retrying = ref("");
const skipping = ref("");
const isBusy = computed(() => Boolean(retrying.value || skipping.value));
const pages = createResource({
  url: "helpdesk.api.article_import.get_pages",
  params: { article_import: props.articleImport, status: "Failed" },
  auto: true,
});
const failed = computed<Page[]>(() => pages.data ?? []);

/** A page that is read leaves the list; one that still fails shows its reason. */
async function retry(page: Page) {
  retrying.value = page.name;
  await runAction(() => readAgain(page), {
    fallback: __("Couldn't sync the page"),
  });
  retrying.value = "";
}

async function readAgain(page: Page) {
  await retryPage(page);
  await pages.reload();
  emit("retried");
}

/** The page joins the import's skip paths and leaves the list. */
async function skip(page: Page) {
  skipping.value = page.name;
  await runAction(() => leaveOut(page), {
    fallback: __("Couldn't skip the page"),
  });
  skipping.value = "";
}

async function leaveOut(page: Page) {
  await call("helpdesk.api.article_import.skip_page", { page: page.name });
  await pages.reload();
  emit("retried");
}
</script>
