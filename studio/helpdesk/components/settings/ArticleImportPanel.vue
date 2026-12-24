<template>
  <ArticleImportScreens class="flex-1" :open-article="openArticle" />
</template>

<script setup lang="ts">
// Studio only finds custom blocks under the app folder.
import ArticleImportScreens from "@helpdesk/shared/settings/ArticleImport/ArticleImportScreens.vue";

// Drafts are edited in the agent app.
function openArticle(articleId: string) {
  window.open(
    `/helpdesk/kb/articles/${encodeURIComponent(articleId)}`,
    "_blank",
    "noopener"
  );
}
</script>
