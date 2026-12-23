<template>
  <ArticleImportScreens
    :open-article="openArticle"
    :on-dirty="(isDirty) => (disableSettingModalOutsideClick = isDirty)"
    :start-import="startImport"
  />
</template>

<script setup lang="ts">
import { startImport } from "@/components/knowledge-base/article-import/articleImportState";
import ArticleImportScreens from "@helpdesk/shared/settings/ArticleImport/ArticleImportScreens.vue";
import { useRouter } from "vue-router";
import {
  disableSettingModalOutsideClick,
  showSettingsModal,
} from "../settingsModal";

const router = useRouter();

function openArticle(articleId: string) {
  showSettingsModal.value = false;
  router.push({ name: "Article", params: { articleId } });
}
</script>
