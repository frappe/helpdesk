<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader
      class="pb-6"
      :title="__('Docs import')"
      :description="
        __(
          'Sites you\'ve imported. Open one to see its pages, or sync it from its menu.'
        )
      "
    >
      <template #actions>
        <Button
          icon-left="lucide-settings-2"
          :label="__('Settings')"
          @click="emit('settings')"
        />
        <Button
          v-if="importHost.startImport"
          variant="solid"
          icon-left="lucide-plus"
          :label="__('New')"
          @click="emit('new')"
        />
      </template>
    </SettingsHeader>
    <div
      v-if="!sources.data"
      class="flex flex-1 items-center justify-center pb-16"
    >
      <LoadingIndicator class="size-5 text-ink-gray-5" />
    </div>

    <div v-else-if="!sources.data.length" class="relative flex-1">
      <EmptyState
        variant="badge"
        :icon="LucideGlobe"
        :title="__('No imports yet')"
        :description="emptyDescription"
      />
    </div>

    <SettingsBody v-else>
      <RecordList
        :columns="columns"
        :items="sources.data"
        :options="options"
        @open="(source) => emit('open', source.name)"
        @menu-open="isConfirmingDelete = false"
      >
        <template #website="{ item }">
          <div class="flex min-w-0 items-center gap-x-2.5 py-2.5">
            <Avatar
              shape="square"
              size="xl"
              :image="item.favicon"
              :label="avatarLabel(item.url)"
              aria-hidden="true"
            />
            <RecordTitle
              :title="item.category_name"
              :subtitle="displayUrl(item.url)"
            />
          </div>
        </template>
        <template #pages="{ item }">
          <span class="text-sm tabular-nums text-ink-gray-6">
            {{ item.pages_crawled }}
          </span>
        </template>
        <template #synced="{ item }">
          <span
            v-if="RUNNING.includes(item.status)"
            class="flex min-w-0 items-center gap-1.5 text-sm text-ink-gray-6"
          >
            <LoadingIndicator class="size-3.5 shrink-0" />
            <span class="truncate">{{ progressText(item) }}</span>
          </span>
          <Tooltip v-else-if="item.error" :text="item.error">
            <span class="truncate text-sm text-ink-red-5">
              {{ __("Couldn't sync") }}
            </span>
          </Tooltip>
          <Tooltip
            v-else-if="item.last_synced_on"
            :text="dateFormat(item.last_synced_on, 'MMM D, YYYY, h:mm A')"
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
import LucideGlobe from "~icons/lucide/globe";
import EmptyState from "../../EmptyState.vue";
import { dateFormat } from "../../timezone";
import RecordList from "./RecordList.vue";
import RecordTitle from "./RecordTitle.vue";
import {
  displayUrl,
  progressText,
  RUNNING,
  SOURCE,
  type Source,
  useWebsiteImportHost,
} from "./websiteImport";

const props = defineProps<{ sources: any }>();
const emit = defineEmits<{
  new: [];
  settings: [];
  open: [name: string];
  edit: [source: Source];
}>();

const importHost = useWebsiteImportHost();
const isConfirmingDelete = ref(false);
const isStarting = ref(false);
const emptyDescription = importHost.startImport
  ? __("Choose New to turn your docs site into draft articles.")
  : __(
      "Start one from the Knowledge Base page in the agent app: choose Create, then From a website."
    );

const columns = [
  { key: "website", label: __("Website"), width: "minmax(0,1fr)" },
  { key: "pages", label: __("Pages"), width: "4rem" },
  { key: "synced", label: __("Last synced"), width: "9rem" },
];

const options = (source: Source) => [
  ...(RUNNING.includes(source.status) ? [] : [syncOption(source)]),
  {
    label: __("Edit"),
    icon: "lucide-edit",
    onClick: () => emit("edit", source),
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

const syncOption = (source: Source) => ({
  label: __("Sync"),
  icon: "lucide-refresh-cw",
  disabled: isStarting.value,
  onClick: () => sync(source),
});

async function sync(source: Source) {
  await runAction(
    () =>
      call("helpdesk.api.docs_import.start_crawl", {
        source: source.name,
      }).finally(() => props.sources.reload()),
    {
      busy: isStarting,
      success: __("Sync started"),
      fallback: __("Couldn't sync this website"),
    }
  );
}

// The site's own name, not a common prefix like www or docs, gives the letter.
function avatarLabel(url: string) {
  return displayUrl(url).replace(/^(www|docs|help|support|kb|api)\./, "");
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
