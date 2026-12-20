<template>
  <AppSidebar :profile-settings="profileSettings" :user-settings="userSettings">
    <template #footer="{ isCollapsed }">
      <div class="flex flex-col gap-2" :class="isCollapsed && 'items-center'">
        <TrialBanner
          v-if="isFCSite && !isCloudSettingsAvailable()"
          :isSidebarCollapsed="isCollapsed"
          :afterUpgrade="() => capture('upgrade_plan_from_trial_banner')"
        />
        <NoticeStack :is-sidebar-collapsed="isCollapsed">
          <TrialCard
            v-if="isBannerVisible('trial')"
            key="trial"
            :is-sidebar-collapsed="isCollapsed"
          />
          <CustomerPortalPermissionBanner
            v-if="isBannerVisible('customer_portal_permission')"
            key="customer_portal_permission"
            :isSidebarCollapsed="isCollapsed"
          />
          <TicketFieldPermissionBanner
            v-if="isBannerVisible('ticket_field_permission')"
            key="ticket_field_permission"
            :isSidebarCollapsed="isCollapsed"
          />
          <TicketSourceBanner
            v-if="isBannerVisible('ticket_source')"
            key="ticket_source"
            :isSidebarCollapsed="isCollapsed"
          />
          <SlaWorkingHoursBanner
            v-if="isBannerVisible('sla_working_hours')"
            key="sla_working_hours"
            :isSidebarCollapsed="isCollapsed"
          />
        </NoticeStack>
      </div>
      <SidebarItem
        v-if="canSendTrialFeedback"
        :label="__('Feedback')"
        icon="lucide-message-square"
        :on-click="() => (showTrialFeedbackModal = true)"
      />
    </template>
  </AppSidebar>

  <SettingsModal v-model="showSettingsModal" />
  <AvailabilityDialog v-model:open="showAvailabilityDialog" start-custom />
  <ShortcutsModal v-model="showShortcutsModal" />
  <TrialFeedbackModal
    v-if="showTrialFeedbackModal"
    v-model="showTrialFeedbackModal"
  />
</template>

<script setup lang="ts">
import { FrappeCloudIcon } from "@/components/icons";
import CustomerPortalPermissionBanner from "@/components/banners/CustomerPortalPermissionBanner.vue";
import TicketFieldPermissionBanner from "@/components/banners/TicketFieldPermissionBanner.vue";
import TicketSourceBanner from "@/components/banners/TicketSourceBanner.vue";
import SlaWorkingHoursBanner from "@/components/banners/SlaWorkingHoursBanner.vue";
import AvailabilityDialog from "@/components/AvailabilityDialog.vue";
import ShortcutsModal from "@/components/modals/ShortcutsModal.vue";
import TrialFeedbackModal from "@/components/modals/TrialFeedbackModal.vue";
import SettingsModal from "@/components/Settings/SettingsModal.vue";
import {
  confirmLoginToFrappeCloud,
  isCloudSettingsAvailable,
} from "@/composables/fc";
import { useApps } from "@/composables/useApps";
import { useAvailabilityMenu } from "@/composables/availabilityMenu";
import { useBanners } from "@/composables/useBanners";
import { useScreenSize } from "@/composables/screen";
import { useAuthStore } from "@/stores/auth";
import { capture } from "@/telemetry";
import { CUSTOMER_PORTAL_ROOT } from "@/utils";
import { SidebarItem } from "frappe-ui";
import { TrialBanner } from "@framework/ui";

import { HelpIcon } from "frappe-ui/icons";
import { computed, h, onMounted, ref } from "vue";
import { useThemeMenuItem } from "@helpdesk/shared/themeMenu";
import { useRouter } from "vue-router";
import AppSidebar from "./AppSidebar.vue";
import NoticeStack from "./NoticeStack.vue";
import TrialCard from "./TrialCard.vue";
import { showShortcutsModal } from "./layoutSettings";

import { useShortcut } from "@helpdesk/shared/shortcuts";
import { __ } from "@/translation";
import LucideKeyboard from "~icons/lucide/keyboard";

import {
  openBillingSettings,
  setActiveSettingsTab,
  showSettingsModal,
} from "../Settings/settingsModal";

const { isMobileView } = useScreenSize();

const router = useRouter();
const authStore = useAuthStore();
const { isVisible: isBannerVisible, banner } = useBanners();

// during a running trial; the framework takes feedback only from System Managers
const showTrialFeedbackModal = ref(false);
const canSendTrialFeedback = computed(() => {
  const trial = banner("trial")?.trial;
  return Boolean(trial) && trial.state !== "Ended" && authStore.isAdmin;
});

const { appsMenuOption } = useApps();
const themeMenuItem = useThemeMenuItem();
const showAvailabilityDialog = ref(false);
const { availabilityMenuItem } = useAvailabilityMenu(
  () => (showAvailabilityDialog.value = true)
);

const isFCSite = ref(window.is_fc_site);

const helpMenuOption = computed(() => ({
  label: __("Help"),
  icon: HelpIcon,
  submenu: [
    {
      label: __("Docs"),
      icon: "lucide-book-open",
      onClick: () => window.open("https://docs.frappe.io/helpdesk"),
    },
    {
      label: __("Support"),
      icon: "lucide-life-buoy",
      onClick: () => window.open("https://t.me/frappedesk"),
    },
  ],
}));

const profileSettings = computed(() => [
  {
    group: __("App"),
    hideLabel: true,
    options: [
      appsMenuOption.value,
      {
        label: __("Customer portal"),
        icon: "lucide-users",
        onClick: () => window.open(CUSTOMER_PORTAL_ROOT),
      },
      isCloudSettingsAvailable()
        ? {
            label: __("Manage billing"),
            icon: "lucide-credit-card",
            onClick: openBillingSettings,
          }
        : {
            label: __("Login to Frappe Cloud"),
            icon: FrappeCloudIcon,
            onClick: () => confirmLoginToFrappeCloud(),
            condition: () => !isMobileView.value && window.is_fc_site,
          },
      {
        label: __("Shortcuts"),
        icon: h(LucideKeyboard),
        onClick: () => (showShortcutsModal.value = true),
      },
      {
        label: __("Settings"),
        icon: "lucide-settings",
        onClick: () => (showSettingsModal.value = true),
      },
    ],
  },
  { group: __("Help"), hideLabel: true, options: [helpMenuOption.value] },
]);

const userSettings = computed(() => [
  {
    label: __("My settings"),
    icon: "lucide-circle-user",
    onClick: () => {
      setActiveSettingsTab("Profile");
      showSettingsModal.value = true;
    },
  },
  ...(authStore.hasAgentRecord ? [availabilityMenuItem.value] : []),
  themeMenuItem.value,
]);

onMounted(() => {
  useShortcut({ key: ",", meta: true }, () => {
    showSettingsModal.value = !showSettingsModal.value;
  });
  // back from provider sign-in: the Email Accounts panel reads ?email_oauth itself
  if (router.currentRoute.value.query.email_oauth) {
    setActiveSettingsTab("Email Accounts");
    showSettingsModal.value = true;
  }
});
</script>
