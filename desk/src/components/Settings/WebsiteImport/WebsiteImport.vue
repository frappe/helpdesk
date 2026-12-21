<template>
  <WebsiteImport
    v-bind="$attrs"
    :socket="$socket"
    :open-article="openArticle"
    :on-dirty="(isDirty) => (disableSettingModalOutsideClick = isDirty)"
    :on-new="() => (showImportDialog = true)"
  />
  <WebsiteImportDialog
    v-model="showImportDialog"
    :on-start="startImport"
    :on-sync="syncImport"
  />
</template>

<script setup lang="ts">
import WebsiteImportDialog from "@/components/knowledge-base/website-import/WebsiteImportDialog.vue";
import {
  startImport,
  syncImport,
} from "@/components/knowledge-base/website-import/websiteImportState";
import { globalStore } from "@/stores/globalStore";
import WebsiteImport from "@helpdesk/shared/settings/WebsiteImport/WebsiteImport.vue";
import { ref } from "vue";
import { useRouter } from "vue-router";
import {
  disableSettingModalOutsideClick,
  showSettingsModal,
} from "../settingsModal";

const { $socket } = globalStore();
const router = useRouter();
const showImportDialog = ref(false);

function openArticle(articleId: string) {
  showSettingsModal.value = false;
  router.push({ name: "Article", params: { articleId } });
}
</script>
