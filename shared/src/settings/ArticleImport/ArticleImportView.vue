<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <ArticleImportHeader
        :title="articleImport?.category_name || title"
        :is-loaded="Boolean(articleImport)"
        :is-running="isImportRunning"
        :is-starting="isStarting"
        :is-pausing="isPausing"
        @back="emit('back')"
        @pause="pause"
        @edit="emit('edit', name)"
        @sync="sync"
      />

      <Alert
        v-if="articleImport?.error && !isImportRunning"
        class="mt-6"
        theme="red"
        :title="articleImport.error"
      />

      <div v-if="!isImportEmpty" class="mt-6 flex items-center gap-2">
        <TextInput
          v-model="search"
          class="grow"
          :debounce="SEARCH_DEBOUNCE_MS"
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
      v-if="!articleImport || !pages.data"
      class="flex flex-1 items-center justify-center pb-16"
    >
      <LoadingIndicator class="size-5 text-ink-gray-5" />
    </div>

    <div v-else-if="!pages.data.length" class="relative flex-1">
      <EmptyState
        variant="badge"
        :icon="LucideFileSearch"
        v-bind="emptyStateText"
        :filtered-description="__('Try another search or status.')"
        :on-clear-filters="isFiltered ? clearFilters : undefined"
      />
    </div>

    <PageList
      v-else
      :article-import="articleImport"
      :pages="pages.data"
      :has-more="pages.hasNextPage"
      :is-loading-more="pages.list.loading"
      @load-more="pagesShown += PAGES_PER_LOAD"
      @changed="pages.reload()"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction, SEARCH_DEBOUNCE_MS } from "../../utils";
import { useIntervalFn, whenever } from "@vueuse/core";
import {
  Alert,
  Button,
  createResource,
  LoadingIndicator,
  Select,
  SettingsHeader,
  TextInput,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import LucideFileSearch from "~icons/lucide/file-search";
import EmptyState from "../../EmptyState.vue";
import PageList from "./PageList.vue";
import ArticleImportHeader from "./ArticleImportHeader.vue";
import {
  API,
  type ArticleImport,
  createPageList,
  isRunning,
  PAGES_PER_LOAD,
  pauseSync,
  POLL_INTERVAL_MS,
  startSyncThenReload,
  useImportProgress,
} from "./articleImport";

const props = defineProps<{ name: string; title: string }>();
const emit = defineEmits<{ back: []; edit: [name: string] }>();

const articleImportResource = createResource({
  url: `${API}.get_import`,
  params: { article_import: props.name },
  auto: true,
});
const articleImport = computed<ArticleImport | undefined>(
  () => articleImportResource.data
);
const isImportRunning = computed(() => isRunning(articleImport.value));

const pagesShown = ref(PAGES_PER_LOAD);
const search = ref("");
const shownStatusFilter = ref("All");
const pages = createPageList({ article_import: props.name });
watch([search, shownStatusFilter, pagesShown], showMatchingPages);

function showMatchingPages() {
  const status = shownStatusFilter.value;
  const text = `%${search.value.trim()}%`;
  pages.update({
    filters: {
      article_import: props.name,
      status: status === "All" ? undefined : status,
    },
    orFilters: { title: ["like", text], url: ["like", text] },
    pageLength: pagesShown.value,
  });
  pages.reload();
}

const isFiltered = computed(
  () => Boolean(search.value.trim()) || shownStatusFilter.value !== "All"
);
const isImportEmpty = computed(() => !pages.data?.length && !isFiltered.value);
const statusOptions = [
  { label: __("All"), value: "All" },
  { label: __("Synced"), value: "Synced" },
  { label: __("Out of sync"), value: "Out of sync" },
  { label: __("Failed"), value: "Failed" },
  { label: __("Removed"), value: "Removed" },
];
const emptyStateText = computed(() =>
  isImportRunning.value
    ? {
        title: __("No pages yet"),
        description: __("Pages appear here as they're read."),
      }
    : {
        title: __("Nothing was read"),
        description: __("Fix the issue above, then sync again."),
      }
);

function clearFilters() {
  search.value = "";
  shownStatusFilter.value = "All";
}

const isStarting = ref(false);
// asked for, and pending until the sync stops
const isPausing = ref(false);

useImportProgress((update) => {
  if (update.name !== props.name || !articleImport.value) return;
  Object.assign(articleImport.value, update);
});
// Pages stream in while a sync runs, and progress sent while the connection was down is lost.
useIntervalFn(() => {
  if (isImportRunning.value) reloadImportAndPages();
}, POLL_INTERVAL_MS);
whenever(() => !isImportRunning.value, onSyncEnded);

function onSyncEnded() {
  isPausing.value = false;
  reloadImportAndPages();
}

function reloadImportAndPages() {
  articleImportResource.reload();
  pages.reload();
}

function sync() {
  return startSyncThenReload(props.name, isStarting, () =>
    articleImportResource.reload()
  );
}

async function pause() {
  isPausing.value = true;
  const wasPauseRequested = await runAction(() => pauseSync(props.name), {
    fallback: __("Couldn't pause the sync"),
  });
  // the sync may have ended already
  await articleImportResource.reload();
  if (!wasPauseRequested || !isImportRunning.value) isPausing.value = false;
}
</script>
