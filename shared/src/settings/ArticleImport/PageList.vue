<template>
  <SettingsBody>
    <RecordList
      :columns="columns"
      :items="pages"
      :options="options"
      :openable="false"
      @menu-open="isConfirmingDelete = false"
    >
      <template #page="{ item }">
        <RecordTitle
          class="py-2.5"
          :title="item.title || pagePath(item.url)"
          :subtitle="
            item.status === 'Failed'
              ? errorText(item.error)
              : pagePath(item.url)
          "
        />
      </template>
      <template #status="{ item }">
        <Badge variant="subtle" v-bind="pageBadge(item)" />
      </template>
    </RecordList>
    <div v-if="hasMore" class="pt-3">
      <Button
        :label="__('Load more')"
        :loading="isLoadingMore"
        @click="emit('more')"
      />
    </div>
  </SettingsBody>
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { askConfirm, ConfirmDelete, runAction } from "../../utils";
import { Badge, Button, call, SettingsBody, toast } from "frappe-ui";
import { ref } from "vue";
import RecordList from "./RecordList.vue";
import RecordTitle from "./RecordTitle.vue";
import {
  errorText,
  noRetryReason,
  type Page,
  retryPage,
  shownStatus,
  urlPath,
  RUNNING,
  type ArticleImport,
  useArticleImportHost,
} from "./articleImport";

const props = defineProps<{
  articleImport: ArticleImport;
  pages: Page[];
  hasMore: boolean;
  isLoadingMore: boolean;
}>();
const emit = defineEmits<{ changed: []; more: [] }>();
const importHost = useArticleImportHost();
const retryingPage = ref("");
const isConfirmingDelete = ref(false);

const columns = [
  { key: "page", label: __("Page"), width: "minmax(0,1fr)" },
  { key: "status", label: __("Status"), width: "7rem" },
];

const THEMES = {
  Synced: "green",
  "Out of sync": "amber",
  Failed: "red",
  Removed: "gray",
};

function pageBadge(page: Page) {
  if (page.name === retryingPage.value)
    return { label: __("Retrying"), theme: "gray" };
  const status = shownStatus(page);
  return { label: __(status), theme: THEMES[status] };
}

const options = (page: Page) => [
  {
    label: __("Retry"),
    icon: "lucide-refresh-cw",
    condition: () => page.status === "Failed" && !noRetryReason(page.error),
    disabled:
      Boolean(retryingPage.value) ||
      RUNNING.includes(props.articleImport.status),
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
    onClick: () => openOriginal(page),
  },
  ...ConfirmDelete({
    isConfirmingDelete,
    onConfirmDelete: () => remove(page),
  }),
];

async function retry(page: Page) {
  retryingPage.value = page.name;
  await runAction(() => readAgain(page), {
    fallback: __("Couldn't sync the page"),
  });
  retryingPage.value = "";
}

async function readAgain(page: Page) {
  const error = await retryPage(page);
  if (error) toast.error(errorText(error));
  else toast.success(__("Page synced"));
  emit("changed");
}

function confirmUpdate(page: Page) {
  askConfirm({
    title: __("Update this article"),
    message: __(
      "This replaces the article with the latest version from the website. Your edits to it will be lost."
    ),
    label: __("Update"),
    action: () => updateArticle(page),
  });
}

async function updateArticle(page: Page) {
  await runAction(
    () =>
      call("helpdesk.api.article_import.update_article", { page: page.name }),
    {
      success: __("Article updated"),
      fallback: __("Couldn't update the article"),
    }
  );
  emit("changed");
}

async function remove(page: Page) {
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

function openOriginal(page: Page) {
  window.open(page.url, "_blank", "noopener");
}

// Paths below the website's own path, e.g. /helpdesk/sla shows as /sla.
function pagePath(url: string) {
  const page = urlPath(url);
  const base = urlPath(props.articleImport.url).replace(/\/$/, "");
  return base && page.startsWith(`${base}/`) ? page.slice(base.length) : page;
}
</script>
