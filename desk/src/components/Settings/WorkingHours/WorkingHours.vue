<template>
  <WorkingHoursView
    v-if="activeWorkingHours !== null"
    :key="activeWorkingHours"
    :name="activeWorkingHours"
    @saved="records.reload()"
  />
  <WorkingHoursList v-else v-model:tab="tab" :records="records" />
</template>

<script setup lang="ts">
import { onUnmounted, ref } from "vue";
import WorkingHoursList from "./WorkingHoursList.vue";
import WorkingHoursView from "./WorkingHoursView.vue";
import { activeWorkingHours, useWorkingHoursList } from "./workingHours";

const tab = ref("list");
const records = useWorkingHoursList();

onUnmounted(() => (activeWorkingHours.value = null));
</script>
