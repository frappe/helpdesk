<template>
  <div class="flex items-start justify-between gap-4">
    <SettingsBackButton
      :label="articleImport?.category_name || title"
      @click="emit('back')"
    />
    <div v-if="articleImport" class="flex shrink-0 items-center gap-2">
      <Button
        v-if="isRunning"
        icon-left="lucide-pause"
        :label="__('Pause')"
        :loading="isCancelling"
        @click="emit('stop')"
      />
      <template v-else>
        <Button
          icon-left="lucide-edit"
          :label="__('Edit')"
          @click="emit('edit')"
        />
        <Button
          variant="solid"
          icon-left="lucide-refresh-cw"
          :label="__('Sync')"
          :loading="isStarting"
          @click="emit('sync')"
        />
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import SettingsBackButton from "../SettingsBackButton.vue";
import { __ } from "../../translation";
import { Button } from "frappe-ui";
import type { ArticleImport } from "./articleImport";

defineProps<{
  articleImport?: ArticleImport;
  title: string;
  isRunning: boolean;
  isStarting: boolean;
  isCancelling: boolean;
}>();
const emit = defineEmits<{
  back: [];
  stop: [];
  edit: [];
  sync: [];
}>();
</script>
