<template>
  <FlowSettingsPanel
    :panel="panel"
    :title="title"
    app="helpdesk"
    v-model:dirty="disableSettingModalOutsideClick"
  />
</template>

<script setup lang="ts">
import {
  FlowSettingsPanel,
  type FlowSettingsPanelName,
} from "@framework/ui/FlowSettings";
import { disableSettingModalOutsideClick } from "./settingsModal";

defineProps<{ panel: FlowSettingsPanelName; title?: string }>();
</script>
