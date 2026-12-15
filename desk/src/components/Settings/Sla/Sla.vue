<template>
  <SlaPolicies v-if="slaActiveScreen.screen == 'list'" />
  <SlaPolicyView v-else-if="slaActiveScreen.screen == 'view'" />
</template>

<script setup lang="ts">
import { slaActiveScreen } from "@/stores/sla";
import SlaPolicies from "./SlaPolicies.vue";
import SlaPolicyView from "./SlaPolicyView.vue";
import { createListResource } from "frappe-ui";
import { onUnmounted, provide, ref } from "vue";
import { SlaPolicyListResourceSymbol } from "@/types";

const slaPolicyListData = createListResource({
  doctype: "HD Service Level Agreement",
  fields: [
    "name",
    "default_sla",
    "enabled",
    "description",
    "rank",
    "creation",
    { working_hours: ["working_hours"] },
  ],
  cache: ["SLAPolicyList"],
  orderBy: "modified desc",
  start: 0,
  pageLength: 999,
  auto: true,
});
const slaSearchQuery = ref("");

provide("slaSearchQuery", slaSearchQuery);
provide(SlaPolicyListResourceSymbol, slaPolicyListData);

onUnmounted(() => {
  slaSearchQuery.value = "";
  slaPolicyListData.filters = {};
});
</script>
