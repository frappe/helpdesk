<template>
  <SettingsBody>
    <ListWithRowMenu
      :columns="columns"
      :rows="pages"
      :options="options"
      :is-openable="false"
      @menu-open="isConfirmingDelete = false"
    >
      <template #page="{ row }">
        <TitleWithSubtitle
          class="py-2.5"
          :title="row.title || pathWithinSite(row.url)"
          :subtitle="
            row.status === 'Failed'
              ? pageErrorText(row.error)
              : pathWithinSite(row.url)
          "
        />
      </template>
      <template #status="{ row }">
        <Badge variant="subtle" v-bind="pageBadge(row)" />
      </template>
    </ListWithRowMenu>
    <div v-if="hasMore" class="pt-3">
      <Button
        :label="__('Load more')"
        :loading="isLoadingMore"
        @click="emit('loadMore')"
      />
    </div>
  </SettingsBody>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { askConfirm, ConfirmDelete, runAction } from "../../utils";
import { Badge, Button, call, SettingsBody, toast } from "frappe-ui";
import { ref } from "vue";
import ListWithRowMenu from "./ListWithRowMenu.vue";
import TitleWithSubtitle from "./TitleWithSubtitle.vue";
import {
  API,
  type ArticleImport,
  canRetry,
  type ImportPage,
  isRunning,
  pageErrorText,
  retryPage,
  shownStatus,
  urlPath,
  useArticleImportHost,
} from "./articleImport";

const props = defineProps<{
  articleImport: ArticleImport;
  pages: ImportPage[];
  hasMore: boolean;
  isLoadingMore: boolean;
}>();
const emit = defineEmits<{ changed: []; loadMore: [] }>();
const importHost = useArticleImportHost();
const retryingPageName = ref("");
const isConfirmingDelete = ref(false);

const columns = [
  { key: "page", label: __("Page"), width: "minmax(0,1fr)" },
  { key: "status", label: __("Status"), width: "7rem" },
];

const STATUS_THEMES = {
  Synced: "green",
  "Out of sync": "amber",
  Failed: "red",
  Removed: "gray",
};

function pageBadge(page: ImportPage) {
  if (page.name === retryingPageName.value)
    return { label: __("Retrying"), theme: "gray" };
  const status = shownStatus(page);
  return { label: __(status), theme: STATUS_THEMES[status] };
}

const options = (page: ImportPage) => [
  {
    label: __("Retry"),
    icon: "lucide-refresh-cw",
    condition: () => page.status === "Failed" && canRetry(page),
    disabled: Boolean(retryingPageName.value) || isRunning(props.articleImport),
    onClick: () => retry(page),
  },
  {
    label: __("Update article"),
    icon: "lucide-file-down",
    condition: () => shownStatus(page) === "Out of sync",
    onClick: () => confirmUpdate(page),
  },
  {
    label: __("Open article"),
    icon: "lucide-file-text",
    condition: () => Boolean(page.article),
    onClick: () => importHost.openArticle(page.article!),
  },
  {
    label: __("Open original"),
    icon: "lucide-external-link",
    onClick: () => window.open(page.url, "_blank", "noopener"),
  },
  ...ConfirmDelete({
    isConfirmingDelete,
    onConfirmDelete: () => remove(page),
  }),
];

async function retry(page: ImportPage) {
  retryingPageName.value = page.name;
  await runAction(() => retryThenReport(page), {
    fallback: __("Couldn't sync the page"),
  });
  retryingPageName.value = "";
}

async function retryThenReport(page: ImportPage) {
  const errorCode = await retryPage(page);
  if (errorCode) toast.error(pageErrorText(errorCode));
  else toast.success(__("Page synced"));
  emit("changed");
}

function confirmUpdate(page: ImportPage) {
  askConfirm({
    title: __("Update this article"),
    message: __(
      "This replaces the article with the latest version from the website. Your edits to it will be lost."
    ),
    label: __("Update"),
    action: () => updateArticle(page),
  });
}

async function updateArticle(page: ImportPage) {
  await runAction(() => call(`${API}.update_article`, { page: page.name }), {
    success: __("Article updated"),
    fallback: __("Couldn't update the article"),
  });
  emit("changed");
}

async function remove(page: ImportPage) {
  await runAction(
    () =>
      call("frappe.client.delete", {
        doctype: "HD Article Import Page",
        name: page.name,
      }),
    {
      success: __("Page deleted"),
      fallback: __("Couldn't delete this page"),
    }
  );
  emit("changed");
}

function pathWithinSite(url: string) {
  const path = urlPath(url);
  const sitePath = urlPath(props.articleImport.url).replace(/\/$/, "");
  const isBelowSite = sitePath && path.startsWith(`${sitePath}/`);
  return isBelowSite ? path.slice(sitePath.length) : path;
}
</script>
