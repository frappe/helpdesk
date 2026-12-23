<template>
  <ArticleImportList
    v-if="step === 'list'"
    :article-imports="articleImports"
    @new="edit()"
    @settings="step = 'settings'"
    @open="open"
    @edit="edit"
  />
  <ArticleImportForm
    v-else-if="step === 'form'"
    :article-import="editing"
    @back="leaveForm"
    @saved="leaveForm"
  />
  <CrawlLimits v-else-if="step === 'settings'" @back="showList" />
  <ArticleImportView
    v-else-if="current"
    :key="current"
    :name="current"
    :title="currentRow?.category_name || ''"
    @back="showList"
    @edit="edit"
  />
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { call, createListResource, toast } from "frappe-ui";
import { computed, ref } from "vue";
import CrawlLimits from "./CrawlLimits.vue";
import ArticleImportForm from "./ArticleImportForm.vue";
import ArticleImportList from "./ArticleImportList.vue";
import ArticleImportView from "./ArticleImportView.vue";
import {
  newDraftsText,
  provideArticleImportHost,
  RUNNING,
  ARTICLE_IMPORT,
  type ArticleImport,
  useImportProgress,
  type ArticleImportHost,
} from "./articleImport";

const props = defineProps<ArticleImportHost>();
provideArticleImportHost(props);

const step = ref<"list" | "form" | "view" | "settings">("list");
const current = ref<string | null>(null);
// none while the form starts a new import
const editing = ref<ArticleImport>();

const articleImports = createListResource({
  doctype: ARTICLE_IMPORT,
  fields: [
    "name",
    "url",
    "favicon",
    "status",
    "error",
    "pages_crawled",
    "last_synced_on",
    "category.category_name as category_name",
  ],
  orderBy: "creation desc",
  pageLength: 500,
  auto: true,
});
const currentRow = computed(() =>
  articleImports.data?.find(
    (articleImport: ArticleImport) => articleImport.name === current.value
  )
);

useImportProgress(props.socket, (update) => {
  const row = articleImports.data?.find(
    (articleImport) => articleImport.name === update.name
  );
  if (!row) return articleImports.reload();
  const wasRunning = RUNNING.includes(row.status);
  Object.assign(row, update);
  if (wasRunning && !RUNNING.includes(row.status)) showResult(row);
});

function showResult(articleImport: ArticleImport) {
  if (articleImport.error) toast.error(articleImport.error);
  else toast.success(newDraftsText(articleImport));
}

function showList() {
  current.value = null;
  step.value = "list";
  articleImports.reload();
}

function open(name: string) {
  current.value = name;
  step.value = "view";
}

// the form opens from the list or from a site's pages
function leaveForm() {
  if (current.value) open(current.value);
  else showList();
}

async function edit(articleImport?: ArticleImport) {
  await runAction(() => openForm(articleImport?.name), {
    fallback: __("Couldn't open this source"),
  });
}

async function openForm(name?: string) {
  // list rows lack the form's fields, so the form gets the whole import
  editing.value = name
    ? await call("helpdesk.api.article_import.get_import", {
        article_import: name,
      })
    : undefined;
  step.value = "form";
}
</script>
