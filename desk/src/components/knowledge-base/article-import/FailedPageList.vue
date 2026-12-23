<template>
  <ScrollArea class="border-t border-outline-gray-1" viewport-class="max-h-48">
    <ul class="py-1">
      <li v-if="!pages.data" class="flex h-9 items-center ps-3">
        <LoadingIndicator class="size-4 text-ink-gray-5" />
      </li>
      <li
        v-else-if="!failedPages.length"
        class="flex h-9 items-center ps-3 text-ink-gray-5"
      >
        {{ __("All pages are read") }}
      </li>
      <li
        v-for="page in failedPages"
        :key="page.name"
        class="flex h-9 items-center gap-2.5 pe-2 ps-3"
      >
        <span
          class="lucide-search-x size-4 shrink-0 text-ink-gray-6"
          aria-hidden="true"
        />
        <Tooltip :text="page.url">
          <span class="max-w-[60%] truncate text-ink-gray-8">
            {{ page.title || urlPath(page.url) }}
          </span>
        </Tooltip>
        <div class="min-w-0 flex-1 truncate text-ink-gray-5">
          <Tooltip :text="noRetryReason(page.error)">
            <span>{{ pageErrorText(page.error) }}</span>
          </Tooltip>
        </div>
        <Button
          v-if="canRetry(page)"
          variant="ghost"
          icon="lucide-refresh-cw"
          :tooltip="__('Retry')"
          :aria-label="__('Retry')"
          :loading="retryingPageName === page.name"
          :disabled="isBusy"
          @click="retry(page)"
        />
        <Button
          variant="ghost"
          :label="__('Skip')"
          :tooltip="__('Leave this page out of later syncs')"
          :loading="skippingPageName === page.name"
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
  API,
  canRetry,
  type ImportPage,
  noRetryReason,
  pageErrorText,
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
  Tooltip,
} from "frappe-ui";
import { computed, ref } from "vue";

const props = defineProps<{ articleImportName: string }>();
const emit = defineEmits<{ changed: [] }>();

const retryingPageName = ref("");
const skippingPageName = ref("");
const isBusy = computed(() =>
  Boolean(retryingPageName.value || skippingPageName.value)
);
const pages = createResource({
  url: `${API}.get_pages`,
  params: { article_import: props.articleImportName, status: "Failed" },
  auto: true,
});
const failedPages = computed<ImportPage[]>(() => pages.data ?? []);

/** A page that is read leaves the list; one that still fails shows its reason. */
async function retry(page: ImportPage) {
  retryingPageName.value = page.name;
  await changeThenReload(() => retryPage(page), __("Couldn't sync the page"));
  retryingPageName.value = "";
}

/** The page joins the import's skip paths and leaves the list. */
async function skip(page: ImportPage) {
  skippingPageName.value = page.name;
  await changeThenReload(
    () => call(`${API}.skip_page`, { page: page.name }),
    __("Couldn't skip the page")
  );
  skippingPageName.value = "";
}

function changeThenReload(change: () => Promise<unknown>, fallback: string) {
  return runAction(() => change().then(reloadAndReport), { fallback });
}

async function reloadAndReport() {
  await pages.reload();
  emit("changed");
}
</script>
