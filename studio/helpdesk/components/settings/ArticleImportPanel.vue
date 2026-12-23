<template>
  <ArticleImports class="flex-1" :socket="socket" :open-article="openArticle" />
</template>

<script setup lang="ts">
// Studio only finds custom blocks under the app folder.
import ArticleImports from "@helpdesk/shared/settings/ArticleImport/ArticleImports.vue";
import { inject } from "vue";

const socket = inject("socket");

// Drafts are edited in the agent app.
function openArticle(articleId: string) {
  window.open(
    `/helpdesk/kb/articles/${encodeURIComponent(articleId)}`,
    "_blank",
    "noopener"
  );
}
</script>
