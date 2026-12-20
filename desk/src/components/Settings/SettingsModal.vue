<template>
  <Dialog
    :open="show"
    @update:open="(open) => (open || !isCloudOverlayOpen()) && (show = open)"
    size="6xl"
    bare
    :dismissible="!disableSettingModalOutsideClick"
  >
    <template #default>
      <div
        class="flex z-50 overflow-hidden"
        :style="{ height: 'calc(100vh - 8rem)' }"
      >
        <div
          :ref="revealActiveGroup"
          class="flex-col rounded-l-6 w-56 shrink-0 ps-1 py-1 bg-surface-sidebar overflow-y-auto hide-scrollbar"
        >
          <h1
            class="h-7.5 px-2 py-[7px] my-[3px] flex cursor-pointer gap-1.5 text-xs-medium text-ink-gray-5 transition-all duration-300 ease-in-out sticky -top-1 z-10 bg-surface-sidebar ml-1"
          >
            {{ __("Account") }}
          </h1>
          <div v-for="tab in tabs" data-settings-group class="last:mb-2">
            <div v-if="!tab.noborder" class="mx-2 my-2.5"></div>

            <div
              v-if="!tab.hideLabel"
              class="h-7.5 px-2 py-[7px] my-[3px] flex cursor-pointer gap-1.5 text-xs-medium text-ink-gray-5 transition-all duration-300 ease-in-out sticky -top-1 z-10 bg-surface-sidebar ml-1"
            >
              <Tooltip :text="__(tab.label)" side="right">
                <span class="truncate">{{ __(tab.label) }}</span>
              </Tooltip>
            </div>

            <nav class="space-y-[3px] pr-2 pl-1">
              <button
                v-for="item in tab.items"
                :key="item.label"
                :aria-current="
                  activeTab?.component === item.component ? 'page' : undefined
                "
                class="flex h-7 w-full items-center gap-2 rounded-4 px-2 py-[7px]"
                :class="[
                  activeTab?.component === item.component
                    ? 'bg-surface-elevation-3 shadow-sm'
                    : 'hover:bg-surface-gray-2',
                ]"
                @click="() => onTabChange(item)"
              >
                <component
                  :is="item.icon"
                  class="h-4 w-4 text-ink-gray-7 shrink-0"
                />
                <Tooltip :text="__(item.label)" side="right">
                  <span class="text-p-sm text-ink-gray-8 truncate">
                    {{ __(item.label) }}
                  </span>
                </Tooltip>
              </button>
            </nav>
          </div>
        </div>
        <div
          class="flex flex-1 flex-col bg-surface-elevation-2 overflow-hidden relative"
        >
          <component
            :is="activeTab.component"
            v-if="activeTab"
            class="h-full flex flex-col w-full"
          />
        </div>
      </div>
    </template>
  </Dialog>
  <!-- mounted per ask: a reopened confirm was left aria-hidden by the modal's focus trap -->
  <ConfirmDialog
    v-if="showConfirmDialog"
    v-model="showConfirmDialog"
    :title="__('Unsaved changes')"
    :message="
      __('Are you sure you want to change tabs? Unsaved changes will be lost.')
    "
    :onConfirm="
      () => {
        disableSettingModalOutsideClick = false;
        pendingTabSwitch?.();
        pendingTabSwitch = null;
      }
    "
    :onCancel="
      () => {
        pendingTabSwitch = null;
      }
    "
  />
</template>
<script setup lang="ts">
import { Dialog, Tooltip } from "frappe-ui";
import { computed, ModelRef } from "vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import {
  activeTab,
  disableSettingModalOutsideClick,
  pendingTabSwitch,
  tabs,
} from "./settingsModal";

const show: ModelRef<boolean> = defineModel();
const isCloudOverlayOpen = () =>
  !!document.querySelector("fc-cloud-settings[overlay-open]");

const showConfirmDialog = computed({
  get: () => Boolean(pendingTabSwitch.value),
  set: (open: boolean) => {
    if (!open) pendingTabSwitch.value = null;
  },
});

// runs once per open: opened on a low tab (e.g. Billing), show its whole group
function revealActiveGroup(nav) {
  nav
    ?.querySelector("[aria-current=page]")
    ?.closest("[data-settings-group]")
    ?.scrollIntoView({ block: "nearest" });
}

function onTabChange(tab) {
  // by component: Flow and Frappe Cloud both have an "Advanced" item
  if (tab.component === activeTab.value?.component) return;
  if (!disableSettingModalOutsideClick.value) {
    activeTab.value = tab;
    return;
  }
  pendingTabSwitch.value = () => (activeTab.value = tab);
}
</script>
