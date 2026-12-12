<template>
  <TransitionRoot :show="sidebarOpened" @after-leave="onSidebarClosed">
    <Dialog as="div" @close="sidebarOpened = false" class="fixed inset-0">
      <TransitionChild
        as="template"
        enter="transition ease-in-out duration-200 transform"
        enter-from="-translate-x-full rtl:translate-x-full"
        enter-to="translate-x-0"
        leave="transition ease-in-out duration-200 transform"
        leave-from="translate-x-0"
        leave-to="-translate-x-full rtl:translate-x-full"
      >
        <div class="relative z-10 h-full w-fit">
          <AppSidebar
            mobile
            :profile-settings="profileSettings"
            :user-settings="userSettings"
          />
        </div>
      </TransitionChild>
      <TransitionChild
        as="template"
        enter="transition-opacity ease-linear duration-200"
        enter-from="opacity-0"
        enter-to="opacity-100"
        leave="transition-opacity ease-linear duration-200"
        leave-from="opacity-100"
        leave-to="opacity-0"
      >
        <DialogOverlay class="fixed inset-0 bg-black-overlay-500" />
      </TransitionChild>
    </Dialog>
  </TransitionRoot>
  <AvailabilityDialog v-model:open="availabilityDialogOpen" />
</template>

<script setup lang="ts">
import {
  Dialog,
  DialogOverlay,
  TransitionChild,
  TransitionRoot,
} from "@headlessui/vue";
import { computed, ref, watch } from "vue";
import { useRoute } from "vue-router";

import { useAuthStore } from "@/stores/auth";
import { CUSTOMER_PORTAL_ROOT } from "@/utils";
import { useThemeMenuItem } from "@helpdesk/shared/themeMenu";

import { mobileSidebarOpened as sidebarOpened } from "@/composables/mobile";
import { useApps } from "@/composables/useApps";
import { __ } from "@/translation";
import AppSidebar from "./AppSidebar.vue";
import { useAvailabilityMenu } from "@/composables/availabilityMenu";
import AvailabilityDialog from "../AvailabilityDialog.vue";

const { appsMenuOption } = useApps();
const route = useRoute();
const authStore = useAuthStore();

const { availabilityRow } = useAvailabilityMenu();
const availabilityDialogOpen = ref(false);

// a phone gets the dialog: it has room for the timer a submenu cannot hold
const availabilityMenuOption = computed(() => ({
  ...availabilityRow.value,
  onClick: () => {
    availabilityDialogPending = true;
    sidebarOpened.value = false;
  },
}));

// headless UI drops focus when the sidebar closes; give it back to the menu
// button, then open the dialog so it returns focus there too
let sidebarOpener: HTMLElement | null = null;
watch(sidebarOpened, (opened) => {
  if (opened) sidebarOpener = document.activeElement as HTMLElement | null;
});

let availabilityDialogPending = false;
function onSidebarClosed() {
  sidebarOpener?.focus();
  if (!availabilityDialogPending) return;
  availabilityDialogPending = false;
  availabilityDialogOpen.value = true;
}

const themeMenuItem = useThemeMenuItem();

const profileSettings = computed(() => [
  appsMenuOption.value,
  {
    label: __("Customer portal"),
    icon: "lucide-users",
    onClick: () => window.open(CUSTOMER_PORTAL_ROOT),
  },
  {
    icon: "lucide-life-buoy",
    label: __("Support"),
    onClick: () => window.open("https://t.me/frappedesk"),
  },
  {
    icon: "lucide-book-open",
    label: __("Docs"),
    onClick: () => window.open("https://docs.frappe.io/helpdesk"),
  },
]);

const userSettings = computed(() => [
  themeMenuItem.value,
  ...(authStore.hasAgentRecord ? [availabilityMenuOption.value] : []),
]);

watch(
  () => route.fullPath,
  () => (sidebarOpened.value = false)
);
</script>
