<template>
  <ArticleImports
    v-bind="$attrs"
    :socket="$socket"
    :open-article="openArticle"
    :on-dirty="(isDirty) => (disableSettingModalOutsideClick = isDirty)"
    :start-import="startImport"
  />
</template>

<script setup lang="ts">
import { startImport } from "@/components/knowledge-base/article-import/articleImportState";
import { globalStore } from "@/stores/globalStore";
import ArticleImports from "@helpdesk/shared/settings/ArticleImport/ArticleImports.vue";
import { useRouter } from "vue-router";
import {
  disableSettingModalOutsideClick,
  showSettingsModal,
} from "../settingsModal";

const { $socket } = globalStore();
const router = useRouter();

function openArticle(articleId: string) {
  showSettingsModal.value = false;
  router.push({ name: "Article", params: { articleId } });
}
</script>
