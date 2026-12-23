<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <SourceHeader
        :source="data"
        :title="title"
        :is-running="isRunning"
        :is-starting="isStarting"
        :is-cancelling="isCancelling"
        @back="emit('back')"
        @stop="stop"
        @edit="data && emit('edit', data)"
        @sync="sync"
      />

      <div v-if="data" class="mt-6 empty:hidden">
        <SyncStatus
          :source="data"
          :is-running="isRunning"
          :is-cancelling="isCancelling"
        />
      </div>

      <div v-if="pages.data?.length" class="mt-6 flex items-center gap-2">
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

    <div v-else-if="!pages.data.length" class="relative flex-1">
      <EmptyState variant="badge" :icon="LucideFileSearch" v-bind="noPages" />
    </div>

    <div v-else-if="!matchingPages.length" class="relative flex-1">
      <EmptyState
        variant="badge"
        :icon="LucideFileSearch"
        :title="__('No pages found')"
        :description="__('Try another search or status.')"
      />
    </div>

    <PageList
      v-else
      :source="data"
      :pages="matchingPages"
      @changed="pages.reload()"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { useDebounceFn, useIntervalFn } from "@vueuse/core";
import {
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
import SourceHeader from "./SourceHeader.vue";
import SyncStatus from "./SyncStatus.vue";
import {
  errorText,
  type Page,
  RUNNING,
  shownStatus,
  type Source,
  urlPath,
  useSourceProgress,
  useWebsiteImportHost,
} from "./websiteImport";

const props = defineProps<{ name: string; title: string }>();
const emit = defineEmits<{
  back: [];
  edit: [source: Source];
}>();
const importHost = useWebsiteImportHost();

const source = createResource({
  url: "helpdesk.api.docs_import.get_source",
  params: { source: props.name },
  auto: true,
});
const pages = createResource({
  url: "helpdesk.api.docs_import.get_pages",
  params: { source: props.name },
  auto: true,
});
const data = computed<Source | undefined>(() => source.data);
const isRunning = computed(() => RUNNING.includes(data.value?.status ?? ""));
const search = ref("");
const shownStatusFilter = ref("All");
const statusOptions = [
  { label: __("All"), value: "All" },
  { label: __("Read"), value: "Read" },
  { label: __("Changed"), value: "Changed" },
  { label: __("Failed"), value: "Failed" },
  { label: __("Removed"), value: "Removed" },
];
const matchingPages = computed(() => pages.data.filter(isMatch));

function isMatch(page: Page) {
  const hasStatus = ["All", shownStatus(page)].includes(
    shownStatusFilter.value
  );
  return (
    hasStatus && shownText(page).includes(search.value.trim().toLowerCase())
  );
}

/** What a row shows: its title, its address and, when it failed, why. */
function shownText(page: Page) {
  const reason = page.error ? errorText(page.error) : "";
  return `${page.title ?? ""} ${urlPath(page.url)} ${reason}`.toLowerCase();
}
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

// Pages stream in while a sync runs; a long list is too heavy to reload more often.
const reloadPages = useDebounceFn(() => pages.reload(), 3000, {
  maxWait: 3000,
});
useSourceProgress(importHost.socket, (update) => {
  if (update.name !== props.name || !source.data) return;
  const wasRunning = isRunning.value;
  Object.assign(source.data, update);
  reloadPages();
  if (wasRunning && !isRunning.value) afterCrawl();
});

// Without a realtime connection no progress arrives, so ask for it instead.
useIntervalFn(async () => {
  if (!isRunning.value || importHost.socket.connected) return;
  await source.reload();
  pages.reload();
  if (!isRunning.value) isCancelling.value = false;
}, 3000);

function afterCrawl() {
  isCancelling.value = false;
  source.reload();
}

async function sync() {
  await runAction(
    () =>
      call("helpdesk.api.docs_import.start_crawl", {
        source: props.name,
      }).finally(() => source.reload()),
    { busy: isStarting, fallback: __("Couldn't sync this website") }
  );
}

async function stop() {
  isCancelling.value = true;
  const isAsked = await runAction(
    () =>
      call("helpdesk.api.docs_import.cancel_crawl", {
        source: props.name,
      }),
    { fallback: __("Couldn't stop the sync") }
  );
  // the crawl may have ended already
  await source.reload();
  if (!isAsked || !isRunning.value) isCancelling.value = false;
}
</script>
