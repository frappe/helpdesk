<template>
  <div class="flex items-start justify-between gap-4">
    <div class="flex min-w-0 flex-col gap-1">
      <SettingsBackButton
        :label="host(source?.url || url)"
        @click="emit('back')"
      />
      <p
        v-if="source"
        class="flex min-w-0 items-center gap-1.5 text-base text-ink-gray-6"
      >
        <span class="truncate">{{ source.category_name }}</span>
        <span aria-hidden="true">·</span>
        <span class="shrink-0">
          {{ countLabel(source.pages_crawled, __("1 page"), __("{0} pages")) }}
        </span>
        <template v-if="source.last_synced_on">
          <span aria-hidden="true">·</span>
          <Tooltip :text="fullDate(source.last_synced_on)">
            <span class="shrink-0">
              {{ __("Synced {0}", [timeAgo(source.last_synced_on)]) }}
            </span>
          </Tooltip>
        </template>
      </p>
    </div>
    <div v-if="source" class="flex shrink-0 items-center gap-2">
      <Button
        v-if="isRunning"
        theme="red"
        icon-left="lucide-x"
        :label="__('Stop sync')"
        :loading="cancelling"
        @click="emit('stop')"
      />
      <template v-else>
        <Button
          icon-left="lucide-settings-2"
          :label="__('Settings')"
          @click="emit('edit')"
        />
        <Button
          variant="solid"
          icon-left="lucide-refresh-cw"
          :label="__('Sync')"
          :loading="starting"
          @click="emit('sync')"
        />
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import SettingsBackButton from "../../../../studio/helpdesk/components/settings/SettingsBackButton.vue";
import { __ } from "../../translation";
import { countLabel, timeAgo } from "../../utils";
import { Button, Tooltip } from "frappe-ui";
import { fullDate, host, type Source } from "./websiteImport";

/** The source's name, what it read, and its settings and sync. */
defineProps<{
  source?: Source;
  url: string;
  isRunning: boolean;
  starting: boolean;
  cancelling: boolean;
}>();
const emit = defineEmits<{
  back: [];
  stop: [];
  edit: [];
  sync: [];
}>();
</script>
