<template>
  <WhatsAppSettings
    v-model:dirty="dirty"
    v-model:builder-open="builderOpen"
    :show-append-actions="false"
  >
    <template #account-settings="{ controller }">
      <WhatsAppTicketToggle :controller="controller" />
    </template>
  </WhatsAppSettings>
</template>

<script setup lang="ts">
import { WhatsAppSettings } from "@whatsapp/ui";
import { onUnmounted, ref, watchEffect } from "vue";
import { disableSettingModalOutsideClick } from "../settingsModal";
import WhatsAppTicketToggle from "./WhatsAppTicketToggle.vue";

const dirty = ref(false);
const builderOpen = ref(false);

watchEffect(() => {
  disableSettingModalOutsideClick.value = dirty.value || builderOpen.value;
});

onUnmounted(() => (disableSettingModalOutsideClick.value = false));
</script>
