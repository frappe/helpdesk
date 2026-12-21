<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader
      class="pb-6"
      :title="__('Docs sync')"
      :description="
        __(
          'Sites you\'ve imported. Open one to change its settings, or sync it from its menu.'
        )
      "
    >
      <template v-if="importHost.onNew" #actions>
        <Button
          variant="solid"
          icon-left="lucide-plus"
          :label="__('New')"
          @click="importHost.onNew"
        />
      </template>
    </SettingsHeader>
    <div
      v-if="!sources.data"
      class="flex flex-1 items-center justify-center pb-16"
    >
      <LoadingIndicator class="size-5 text-ink-gray-5" />
    </div>

    <div
      v-else-if="!sources.data.length"
      class="flex flex-1 flex-col items-center justify-center pb-16 text-center"
    >
      <div class="grid size-12 place-items-center rounded-6 bg-surface-gray-2">
        <span class="lucide-globe size-5 text-ink-gray-6" aria-hidden="true" />
      </div>
      <p class="mt-4 text-lg font-semibold text-ink-gray-8">
        {{ __("No imports yet") }}
      </p>
      <p class="mt-1.5 max-w-80 text-p-base text-ink-gray-6">
        {{
          importHost.onNew
            ? __("Choose New to turn your docs site into draft articles.")
            : __(
                "Start one from the Knowledge Base page in the agent app: choose Create, then From a website."
              )
        }}
      </p>
    </div>

    <SettingsBody v-else>
      <RecordList
        :columns="columns"
        :items="sources.data"
        :options="options"
        @open="(source) => emit('edit', source)"
        @menu-open="isConfirmingDelete = false"
      >
        <template #website="{ item }">
          <div class="flex min-w-0 items-center gap-2">
            <Avatar
              shape="square"
              size="sm"
              :image="item.favicon"
              :label="siteLetter(item.url)"
              aria-hidden="true"
            />
            <p class="truncate text-base text-ink-gray-5">
              <span class="text-base-medium text-ink-gray-7">{{
                domain(item.url)
              }}</span
              >{{ host(item.url).slice(domain(item.url).length) }}
            </p>
          </div>
        </template>
        <template #category="{ item }">
          <span class="truncate text-sm text-ink-gray-6">
            {{ item.category_name }}
          </span>
        </template>
        <template #pages="{ item }">
          <span class="text-sm tabular-nums text-ink-gray-6">
            {{ item.pages_crawled }}
          </span>
        </template>
        <template #synced="{ item }">
          <span
            v-if="RUNNING.includes(item.status)"
            class="truncate text-sm text-ink-gray-6"
          >
            {{ progressText(item) }}
          </span>
          <Tooltip v-else-if="item.error" :text="item.error">
            <span class="truncate text-sm text-ink-red-5">
              {{ __("Couldn't sync") }}
            </span>
          </Tooltip>
          <Tooltip
            v-else-if="item.last_synced_on"
            :text="fullDate(item.last_synced_on)"
          >
            <span class="text-sm tabular-nums text-ink-gray-6">
              {{ timeAgo(item.last_synced_on) }}
            </span>
          </Tooltip>
          <span v-else class="text-sm text-ink-gray-5">{{ __("Never") }}</span>
        </template>
      </RecordList>
    </SettingsBody>
  </div>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { ConfirmDelete, runAction, timeAgo } from "../../utils";
import {
  Avatar,
  Button,
  call,
  LoadingIndicator,
  SettingsBody,
  SettingsHeader,
  Tooltip,
} from "frappe-ui";
import { ref } from "vue";
import RecordList from "./RecordList.vue";
import {
  domain,
  fullDate,
  host,
  progressText,
  RUNNING,
  SOURCE,
  type Source,
  useWebsiteImportHost,
} from "./websiteImport";

const props = defineProps<{ sources: any }>();
const emit = defineEmits<{
  open: [name: string];
  edit: [source: Source];
}>();

const importHost = useWebsiteImportHost();
const isConfirmingDelete = ref(false);
const isStarting = ref(false);

const columns = [
  { key: "website", label: __("Website"), width: "minmax(0,1fr)" },
  { key: "category", label: __("Category"), width: "8rem" },
  { key: "pages", label: __("Pages"), width: "4rem" },
  { key: "synced", label: __("Last synced"), width: "9rem" },
];

const options = (source: Source) => [
  {
    label: __("Sync"),
    icon: "lucide-refresh-cw",
    disabled: isStarting.value,
    onClick: () => sync(source),
  },
  {
    label: __("View pages"),
    icon: "lucide-file-text",
    onClick: () => emit("open", source.name),
  },
  {
    label: __("Open website"),
    icon: "lucide-external-link",
    onClick: () => window.open(source.url, "_blank", "noopener"),
  },
  ...ConfirmDelete({
    isConfirmingDelete,
    onConfirmDelete: () => remove(source),
  }),
];

async function sync(source: Source) {
  await runAction(
    () =>
      call("helpdesk.api.knowledge_source.start_crawl", {
        source: source.name,
      }).finally(() => props.sources.reload()),
    { busy: isStarting, fallback: __("Couldn't sync this website") }
  );
}

// The site's own name, not a common prefix like www or docs, gives the letter.
function siteLetter(url: string) {
  return host(url).replace(/^(www|docs|help|support|kb|api)\./, "");
}

async function remove(source: Source) {
  await runAction(
    () => call("frappe.client.delete", { doctype: SOURCE, name: source.name }),
    {
      success: __("Website deleted"),
      fallback: __("Couldn't delete this website"),
    }
  );
  props.sources.reload();
}
</script>
