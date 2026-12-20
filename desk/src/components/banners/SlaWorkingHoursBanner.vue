<template>
  <SidebarBanner
    v-model:open="open"
    banner="sla_working_hours"
    :title="__('Update on SLAs')"
    :description="__('SLA working hours are now Working Hours')"
    :dialog-title="__('SLA working hours are now Working Hours')"
    :is-sidebar-collapsed="isSidebarCollapsed"
  >
    <div
      v-for="section in SECTIONS"
      :key="section.title"
      class="flex flex-col gap-1"
    >
      <div class="font-medium text-ink-gray-9">{{ section.title }}</div>
      <p>{{ section.text }}</p>
    </div>
    <template #actions="{ dismiss }">
      <div class="flex gap-2">
        <Button
          class="flex-1"
          :label="__('Open Working Hours')"
          @click="dismiss().then(openWorkingHours)"
        />
        <Button
          class="flex-1"
          :label="__('Docs')"
          :icon-right="LucideArrowUpRight"
          @click="openDocs(dismiss)"
        />
      </div>
    </template>
  </SidebarBanner>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { ref } from "vue";
import LucideArrowUpRight from "~icons/lucide/arrow-up-right";
import {
  setActiveSettingsTab,
  showSettingsModal,
} from "../Settings/settingsModal";
import SidebarBanner from "./SidebarBanner.vue";

defineProps<{ isSidebarCollapsed: boolean }>();

const SECTIONS = [
  {
    title: __("What changed"),
    text: __(
      "Working hours and holiday lists are no longer set inside each SLA policy. You set them once in Settings › Working Hours, with an optional break per day. An SLA policy links one or more of them."
    ),
  },
  {
    title: __("Updated for you"),
    text: __(
      "We copied the days and holiday list of each SLA policy into a Working Hours record. Policies with the same days and holiday list share one record. We named each record after one of its policies, so you may want to rename it, for example to “Weekdays 9–5”. Your due times stay the same."
    ),
  },
  {
    title: __("To enable this feature"),
    text: __(
      "Give your agents their working hours in Settings › Agents. Then turn on Enable agent shifts in Settings › General. New tickets then go only to agents on shift."
    ),
  },
];

const DOCS_URL = "https://docs.frappe.io/helpdesk/service-level-agreement";

const open = ref(false);

function openWorkingHours() {
  open.value = false;
  setActiveSettingsTab("Working Hours");
  showSettingsModal.value = true;
}

function openDocs(dismiss: () => Promise<void>) {
  // open the tab first: a browser blocks one opened after a request
  window.open(DOCS_URL, "_blank", "noopener");
  dismiss();
}
</script>
