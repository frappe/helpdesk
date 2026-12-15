<template>
  <WorkingHoursView
    v-if="activeWorkingHours"
    :key="activeWorkingHours"
    :name="activeWorkingHours"
    @saved="records.reload()"
  />
  <WorkingHoursList v-else v-model:tab="tab" :records="records" />
</template>

<script setup lang="ts">
import { createListResource } from "frappe-ui";
import { onUnmounted, ref } from "vue";
import WorkingHoursList from "./WorkingHoursList.vue";
import WorkingHoursView from "./WorkingHoursView.vue";
import { activeWorkingHours } from "./workingHours";

const tab = ref("list");
const records = createListResource({
  doctype: "HD Working Hours",
  fields: [
    "name",
    "color",
    {
      hours: ["workday", "start_time", "end_time", "break_start", "break_end"],
    },
  ],
  cache: ["WorkingHoursList"],
  orderBy: "creation asc",
  pageLength: 999,
  auto: true,
});

onUnmounted(() => (activeWorkingHours.value = null));
</script>
