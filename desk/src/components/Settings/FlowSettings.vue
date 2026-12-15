<template>
  <FlowSettingsPanel
    :panel="panel"
    :title="title"
    :app="['helpdesk', 'frappe']"
    v-model:dirty="disableSettingModalOutsideClick"
    @ready="setActiveSettingsTab('Models')"
  />
</template>

<script setup lang="ts">
import {
  FlowSettingsPanel,
  type FlowSettingsPanelName,
} from "@framework/ui/FlowSettings";
import {
  disableSettingModalOutsideClick,
  setActiveSettingsTab,
} from "./settingsModal";

defineProps<{ panel: FlowSettingsPanelName; title?: string }>();
</script>
