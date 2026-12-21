<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader class="pb-6">
      <SourceHeader
        :source="data"
        :url="url"
        :is-running="isRunning"
        :is-isStarting="isStarting"
        :is-isCancelling="isCancelling"
        @back="emit('back')"
        @stop="stop"
        @edit="data && emit('edit', data)"
        @sync="sync"
      />

      <div v-if="data" class="mt-6 empty:hidden">
        <SyncStatus
          :source="data"
          :is-running="isRunning"
          :is-isCancelling="isCancelling"
        />
      </div>
    </SettingsHeader>

    <div
      v-if="!data || !pages.data"
      class="flex flex-1 items-center justify-center pb-16"
    >
      <LoadingIndicator class="size-5 text-ink-gray-5" />
    </div>

    <div
      v-else-if="!pages.data.length"
      class="flex flex-1 flex-col items-center justify-center pb-16 text-center"
    >
      <span
        class="lucide-file-search size-6 text-ink-gray-4"
        aria-hidden="true"
      />
      <p class="mt-3 text-base font-medium text-ink-gray-7">
        {{ isRunning ? __("No pages yet") : __("Nothing was read") }}
      </p>
      <p class="mt-1 text-p-sm text-ink-gray-5">
        {{
          isRunning
            ? __("Pages appear here as they're read.")
            : __("Fix the issue above, then sync again.")
        }}
      </p>
    </div>

    <PageList
      v-else
      :source="data"
      :pages="pages.data"
      @retried="pages.reload()"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { useDebounceFn, useIntervalFn } from "@vueuse/core";
import {
  call,
  createResource,
  LoadingIndicator,
  SettingsHeader,
} from "frappe-ui";
import { computed, ref } from "vue";
import PageList from "./PageList.vue";
import SourceHeader from "./SourceHeader.vue";
import SyncStatus from "./SyncStatus.vue";
import {
  RUNNING,
  type Source,
  useSourceProgress,
  useWebsiteImportHost,
} from "./websiteImport";

const props = defineProps<{ name: string; url: string }>();
const emit = defineEmits<{
  back: [];
  edit: [source: Source];
}>();
const importHost = useWebsiteImportHost();

const source = createResource({
  url: "helpdesk.api.knowledge_source.get_source",
  params: { source: props.name },
  auto: true,
});
const pages = createResource({
  url: "helpdesk.api.knowledge_source.get_pages",
  params: { source: props.name },
  auto: true,
});
const data = computed<Source | undefined>(() => source.data);
const isRunning = computed(() => RUNNING.includes(data.value?.status ?? ""));
const isStarting = ref(false);
const isCancelling = ref(false);

// Pages stream in while a crawl runs; reload them at most once a second.
const reloadPages = useDebounceFn(() => pages.reload(), 1000, {
  maxWait: 1000,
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
      call("helpdesk.api.knowledge_source.start_crawl", {
        source: props.name,
      }).finally(() => source.reload()),
    { busy: isStarting, fallback: __("Couldn't sync this website") }
  );
}

async function stop() {
  isCancelling.value = true;
  const isAsked = await runAction(
    () =>
      call("helpdesk.api.knowledge_source.cancel_crawl", {
        source: props.name,
      }),
    { fallback: __("Couldn't stop the sync") }
  );
  // the crawl may have ended already
  await source.reload();
  if (!isAsked || !isRunning.value) isCancelling.value = false;
}
</script>
