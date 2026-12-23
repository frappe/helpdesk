<template>
  <ArticleImportList
    v-if="screen === 'list'"
    :article-imports="articleImports"
    @new="showForm()"
    @settings="screen = 'settings'"
    @open="open"
    @edit="showForm"
  />
  <ArticleImportForm
    v-else-if="screen === 'form'"
    :article-import="importBeingEdited"
    @back="leaveForm"
    @saved="leaveForm"
  />
  <ArticleImportSettings v-else-if="screen === 'settings'" @back="showList" />
  <ArticleImportView
    v-else-if="openImportName"
    :key="openImportName"
    :name="openImportName"
    :title="openImportRow?.category_name || ''"
    @back="showList"
    @edit="showForm"
  />
</template>

<script setup lang="ts">
import { __ } from "../../translation";
import { runAction } from "../../utils";
import { createListResource, toast } from "frappe-ui";
import { computed, ref } from "vue";
import ArticleImportForm from "./ArticleImportForm.vue";
import ArticleImportList from "./ArticleImportList.vue";
import ArticleImportSettings from "./ArticleImportSettings.vue";
import ArticleImportView from "./ArticleImportView.vue";
import {
  ARTICLE_IMPORT,
  type ArticleImport,
  type ArticleImportHost,
  getImport,
  isRunning,
  newDraftsText,
  provideArticleImportHost,
  useImportProgress,
} from "./articleImport";

const props = defineProps<ArticleImportHost>();
provideArticleImportHost(props);

const screen = ref<"list" | "form" | "view" | "settings">("list");
const openImportName = ref<string | null>(null);
// none while the form starts a new import
const importBeingEdited = ref<ArticleImport>();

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
const openImportRow = computed(() => listedImport(openImportName.value));

function listedImport(name?: string | null): ArticleImport | undefined {
  return name ? articleImports.getRow(name) : undefined;
}

useImportProgress((update) => {
  const row = listedImport(update.name);
  if (!row) {
    articleImports.reload();
    return;
  }
  const wasRunning = isRunning(row);
  Object.assign(row, update);
  if (wasRunning && !isRunning(row)) toastResult(row);
});

function toastResult(articleImport: ArticleImport) {
  if (articleImport.error) toast.error(articleImport.error);
  else toast.success(newDraftsText(articleImport));
}

function showList() {
  openImportName.value = null;
  screen.value = "list";
  articleImports.reload();
}

function open(name: string) {
  openImportName.value = name;
  screen.value = "view";
}

// the form opens from the list or from an import's pages
function leaveForm() {
  if (openImportName.value) open(openImportName.value);
  else showList();
}

/** Without a name, the form starts a new import. */
async function showForm(name?: string) {
  await runAction(() => loadForm(name), {
    fallback: __("Couldn't open this source"),
  });
}

async function loadForm(name?: string) {
  // list rows lack the form's fields, so the form gets the whole import
  importBeingEdited.value = name ? await getImport(name) : undefined;
  screen.value = "form";
}
</script>
