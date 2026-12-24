<template>
  <div class="flex h-full w-full flex-col">
    <SettingsHeader
      class="pb-6"
      :title="__('Article import')"
      :description="__('Manage past imported articles in one place.')"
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
      v-if="!articleImports.data"
      class="flex flex-1 items-center justify-center pb-16"
    >
      <LoadingIndicator class="size-5 text-ink-gray-5" />
    </div>

    <div v-else-if="!articleImports.data.length" class="relative flex-1">
      <EmptyState
        variant="badge"
        :icon="LucideGlobe"
        :title="__('No imports yet')"
        :description="emptyDescription"
      />
    </div>

    <SettingsBody v-else>
      <ListWithRowMenu
        :columns="columns"
        :rows="articleImports.data"
        :options="options"
        @open="(articleImport) => emit('open', articleImport.name)"
        @menu-open="isConfirmingDelete = false"
      >
        <template #source="{ row }">
          <div class="flex min-w-0 items-center gap-x-2.5 py-2.5">
            <Avatar
              shape="square"
              size="xl"
              :image="row.favicon"
              :label="avatarLabel(row.url)"
              aria-hidden="true"
            />
            <TitleWithSubtitle
              :title="row.category_name"
              :subtitle="displayUrl(row.url)"
            />
          </div>
        </template>
        <template #pages="{ row }">
          <span class="text-sm tabular-nums text-ink-gray-6">
            {{ row.pages_crawled }}
          </span>
        </template>
        <template #lastSynced="{ row }">
          <span
            v-if="isRunning(row)"
            class="flex min-w-0 items-center gap-1.5 text-sm text-ink-gray-6"
          >
            <LoadingIndicator class="size-3.5 shrink-0" />
            <span class="truncate">{{ progressText(row) }}</span>
          </span>
          <Tooltip v-else-if="row.error" :text="row.error">
            <span class="truncate text-sm text-ink-red-5">
              {{ __("Couldn't sync") }}
            </span>
          </Tooltip>
          <Tooltip
            v-else-if="row.last_synced_on"
            :text="dateFormat(row.last_synced_on, 'MMM D, YYYY, h:mm A')"
          >
            <span class="text-sm tabular-nums text-ink-gray-6">
              {{ timeAgo(row.last_synced_on) }}
            </span>
          </Tooltip>
          <span v-else class="text-sm text-ink-gray-5">{{ __("Never") }}</span>
        </template>
      </ListWithRowMenu>
    </SettingsBody>
  </div>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { ConfirmDelete, getErrorMessage, timeAgo } from "../../utils";
import {
  Avatar,
  Button,
  LoadingIndicator,
  SettingsBody,
  SettingsHeader,
  toast,
  Tooltip,
} from "frappe-ui";
import { ref } from "vue";
import LucideGlobe from "~icons/lucide/globe";
import EmptyState from "../../EmptyState.vue";
import { dateFormat } from "../../timezone";
import ListWithRowMenu from "./ListWithRowMenu.vue";
import TitleWithSubtitle from "./TitleWithSubtitle.vue";
import {
  displayUrl,
  isRunning,
  progressText,
  startSyncThenReload,
  type ArticleImport,
  useArticleImportHost,
} from "./articleImport";

const props = defineProps<{ articleImports: any }>();
const emit = defineEmits<{
  new: [];
  settings: [];
  open: [name: string];
  edit: [name: string];
}>();

const importHost = useArticleImportHost();
const isConfirmingDelete = ref(false);
const isStarting = ref(false);
const emptyDescription = importHost.startImport
  ? __("Choose New to turn your docs site into draft articles.")
  : __(
      "Start one from the Knowledge Base page in the agent app: choose Create, then From a website."
    );

const columns = [
  { key: "source", label: __("Source"), width: "minmax(0,1fr)" },
  { key: "pages", label: __("Pages"), width: "4rem" },
  { key: "lastSynced", label: __("Last synced"), width: "9rem" },
];

const options = (articleImport: ArticleImport) => [
  {
    label: __("Sync"),
    icon: "lucide-refresh-cw",
    condition: () => !isRunning(articleImport),
    disabled: isStarting.value,
    onClick: () => sync(articleImport),
  },
  {
    label: __("Edit"),
    icon: "lucide-edit",
    onClick: () => emit("edit", articleImport.name),
  },
  {
    label: __("Open website"),
    icon: "lucide-external-link",
    onClick: () => window.open(articleImport.url, "_blank", "noopener"),
  },
  ...ConfirmDelete({
    isConfirmingDelete,
    onConfirmDelete: () => remove(articleImport),
  }),
];

function sync(articleImport: ArticleImport) {
  return startSyncThenReload(articleImport.name, isStarting, () =>
    props.articleImports.reload()
  );
}

// The site's own name, not a common prefix like www or docs, gives the letter.
function avatarLabel(url: string) {
  return displayUrl(url).replace(/^(www|docs|help|support|kb|api)\./, "");
}

function remove(articleImport: ArticleImport) {
  props.articleImports.delete.submit(articleImport.name, {
    onSuccess: () => toast.success(__("Source deleted")),
    onError: (error) =>
      getErrorMessage(error, true, __("Couldn't delete this source")),
  });
}
</script>
