<template>
  <div class="flex items-start justify-between gap-4">
    <SettingsBackButton :label="title" @click="emit('back')" />
    <div v-if="isLoaded" class="flex shrink-0 items-center gap-2">
      <Button
        v-if="isRunning"
        icon-left="lucide-pause"
        :label="__('Pause')"
        :loading="isPausing"
        @click="emit('pause')"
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

defineProps<{
  title: string;
  isLoaded: boolean;
  isRunning: boolean;
  isStarting: boolean;
  isPausing: boolean;
}>();
const emit = defineEmits<{
  back: [];
  pause: [];
  edit: [];
  sync: [];
}>();
</script>
