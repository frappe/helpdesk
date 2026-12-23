<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <ArticleImportHeader
        :article-import="data"
        :title="title"
        :is-running="isRunning"
        :is-starting="isStarting"
        :is-cancelling="isCancelling"
        @back="emit('back')"
        @stop="stop"
        @edit="data && emit('edit', data)"
        @sync="sync"
      />

      <Alert
        v-if="data?.error && !isRunning"
        class="mt-6"
        theme="red"
        :title="data.error"
      />

      <div v-if="hasPages" class="mt-6 flex items-center gap-2">
        <TextInput
          v-model="search"
          class="grow"
          :placeholder="__('Search')"
          :aria-label="__('Search pages')"
        >
          <template #prefix>
            <span
              class="lucide-search size-4 text-ink-gray-5"
              aria-hidden="true"
            />
          </template>
          <template v-if="search" #suffix>
            <Button
              variant="ghost"
              size="xs"
              icon="lucide-x"
              :label="__('Clear search')"
              @click="search = ''"
            />
          </template>
        </TextInput>
        <Select
          v-model="shownStatusFilter"
          variant="subtle"
          side="bottom"
          align="end"
          :options="statusOptions"
          :aria-label="__('Status')"
        />
      </div>
    </SettingsHeader>

    <div
      v-if="!data || !pages.data"
      class="flex flex-1 items-center justify-center pb-16"
    >
      <LoadingIndicator class="size-5 text-ink-gray-5" />
    </div>

    <div v-else-if="!hasPages" class="relative flex-1">
      <EmptyState variant="badge" :icon="LucideFileSearch" v-bind="noPages" />
    </div>

    <div v-else-if="!pages.data.length" class="relative flex-1">
      <EmptyState
        variant="badge"
        :icon="LucideFileSearch"
        :title="__('No pages found')"
        :description="__('Try another search or status.')"
      />
    </div>

    <PageList
      v-else
      :article-import="data"
      :pages="pages.data"
      :has-more="pages.data.length >= pageLength"
      :is-loading-more="pages.loading"
      @more="pageLength += PAGE_LENGTH"
      @changed="pages.reload()"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { useDebounceFn, useIntervalFn, watchDebounced } from "@vueuse/core";
import {
  Alert,
  Button,
  call,
  createResource,
  LoadingIndicator,
  Select,
  SettingsHeader,
  TextInput,
} from "frappe-ui";
import { computed, ref } from "vue";
import LucideFileSearch from "~icons/lucide/file-search";
import EmptyState from "../../EmptyState.vue";
import PageList from "./PageList.vue";
import ArticleImportHeader from "./ArticleImportHeader.vue";
import {
  RUNNING,
  type ArticleImport,
  useImportProgress,
  useArticleImportHost,
} from "./articleImport";

const props = defineProps<{ name: string; title: string }>();
const emit = defineEmits<{
  back: [];
  edit: [articleImport: ArticleImport];
}>();
const importHost = useArticleImportHost();

const articleImport = createResource({
  url: "helpdesk.api.article_import.get_import",
  params: { article_import: props.name },
  auto: true,
});
const PAGE_LENGTH = 50;
const pageLength = ref(PAGE_LENGTH);
const search = ref("");
const shownStatusFilter = ref("All");
const pages = createResource({
  url: "helpdesk.api.article_import.get_pages",
  makeParams: () => ({
    article_import: props.name,
    status: shownStatusFilter.value === "All" ? null : shownStatusFilter.value,
    search: search.value.trim(),
    page_length: pageLength.value,
  }),
  auto: true,
});
watchDebounced([search, shownStatusFilter, pageLength], () => pages.reload(), {
  debounce: 300,
});
const data = computed<ArticleImport | undefined>(() => articleImport.data);
const isRunning = computed(() => RUNNING.includes(data.value?.status ?? ""));
const isFiltered = computed(
  () => Boolean(search.value.trim()) || shownStatusFilter.value !== "All"
);
const hasPages = computed(
  () => Boolean(pages.data?.length) || isFiltered.value
);
const statusOptions = [
  { label: __("All"), value: "All" },
  { label: __("Synced"), value: "Synced" },
  { label: __("Out of sync"), value: "Out of sync" },
  { label: __("Failed"), value: "Failed" },
  { label: __("Removed"), value: "Removed" },
];
const isStarting = ref(false);
const isCancelling = ref(false);
const noPages = computed(() =>
  isRunning.value
    ? {
        title: __("No pages yet"),
        description: __("Pages appear here as they're read."),
      }
    : {
        title: __("Nothing was read"),
        description: __("Fix the issue above, then sync again."),
      }
);

// Pages stream in while a sync runs; only the part shown is asked for again.
const reloadPages = useDebounceFn(() => pages.reload(), 3000, {
  maxWait: 3000,
});
useImportProgress(importHost.socket, (update) => {
  if (update.name !== props.name || !articleImport.data) return;
  const wasRunning = isRunning.value;
  Object.assign(articleImport.data, update);
  reloadPages();
  if (wasRunning && !isRunning.value) afterCrawl();
});

// Without a realtime connection no progress arrives, so ask for it instead.
useIntervalFn(async () => {
  if (!isRunning.value || importHost.socket.connected) return;
  await articleImport.reload();
  pages.reload();
  if (!isRunning.value) isCancelling.value = false;
}, 3000);

function afterCrawl() {
  isCancelling.value = false;
  articleImport.reload();
}

async function sync() {
  await runAction(
    () =>
      call("helpdesk.api.article_import.start_crawl", {
        article_import: props.name,
      }).finally(() => articleImport.reload()),
    {
      busy: isStarting,
      success: __("Sync started"),
      fallback: __("Couldn't sync this source"),
    }
  );
}

async function stop() {
  isCancelling.value = true;
  const isAsked = await runAction(
    () =>
      call("helpdesk.api.article_import.cancel_crawl", {
        article_import: props.name,
      }),
    { fallback: __("Couldn't pause the sync") }
  );
  // the crawl may have ended already
  await articleImport.reload();
  if (!isAsked || !isRunning.value) isCancelling.value = false;
}
</script>
