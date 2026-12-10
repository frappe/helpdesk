<template>
  <!-- the panel draws no padding, so it gets the other settings pages' -->
  <div class="flex h-full flex-col px-[4.4rem] pb-6 pt-10">
    <WhatsAppSettings
      v-model:dirty="dirty"
      v-model:builder-open="builderOpen"
      app="helpdesk"
      :show-append-actions="false"
      :custom-tabs="customTabs"
    >
      <template #header="{ title, dirty: unsaved }">
        <div class="flex items-center gap-2">
          <h1 class="text-lg font-semibold text-ink-gray-8">{{ title }}</h1>
          <UnsavedBadge :show="unsaved" />
        </div>
        <p class="text-base text-ink-gray-6">
          {{
            __("Templates, Flows, accounts and the Meta Cloud API connection.")
          }}
        </p>
      </template>
      <template #account-settings="{ controller }">
        <WhatsAppTicketToggle :controller="controller" />
      </template>
      <template #custom-tab="{ settings, canWrite }">
        <AutomatedMessages :settings="settings" :can-write="canWrite" />
      </template>
    </WhatsAppSettings>
  </div>
</template>

<script setup lang="ts">
import UnsavedBadge from "@/components/UnsavedBadge.vue";
import { __ } from "@/translation";
import { WhatsAppSettings } from "@whatsapp/ui";
import { onUnmounted, ref, watchEffect } from "vue";
import { disableSettingModalOutsideClick } from "../settingsModal";
import AutomatedMessages from "./AutomatedMessages.vue";
import WhatsAppTicketToggle from "./WhatsAppTicketToggle.vue";

const dirty = ref(false);
const builderOpen = ref(false);
const customTabs = [{ value: "messages", label: __("Automated messages") }];

watchEffect(() => {
  disableSettingModalOutsideClick.value = dirty.value || builderOpen.value;
});

onUnmounted(() => (disableSettingModalOutsideClick.value = false));
</script>
