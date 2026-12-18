<template>
  <AppSidebar :profile-settings="profileSettings" :user-settings="userSettings">
    <template #footer="{ isCollapsed }">
      <div class="flex flex-col gap-2" :class="isCollapsed && 'items-center'">
        <TrialBanner
          v-if="isFCSite && !isCloudSettingsAvailable()"
          :isSidebarCollapsed="isCollapsed"
          :afterUpgrade="() => capture('upgrade_plan_from_trial_banner')"
        />
        <GettingStartedBanner
          v-if="showOnboardingBanner"
          :isSidebarCollapsed="isCollapsed"
          appName="helpdesk"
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
  <HelpModal
    v-if="showHelpModal"
    v-model="showHelpModal"
    v-model:articles="articles"
    appName="helpdesk"
    title="Frappe Helpdesk"
    :logo="logo"
    docsLink="https://docs.frappe.io/helpdesk"
    :afterSkip="(step: string) => capture('onboarding_step_skipped_' + step)"
    :afterSkipAll="() => capture('onboarding_steps_skipped')"
    :afterReset="(step: string) => capture('onboarding_step_reset_' + step)"
    :afterResetAll="() => capture('onboarding_steps_reset')"
  />
  <IntermediateStepModal
    v-model="showIntermediateModal"
    :currentStep="currentStep"
  />
</template>

<script setup lang="ts">
import HDLogo from "@/assets/logos/HDLogo.vue";
import {
  ArticleIcon,
  FrappeCloudIcon,
  InviteCustomer,
} from "@/components/icons";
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
import { showNewContactModal } from "@/pages/contact/dialogState";
import {
  showAssignmentModal,
  showCommentBox,
  showEmailBox,
} from "@/pages/ticket/modalStates";
import { useAuthStore } from "@/stores/auth";
import { capture } from "@/telemetry";
import { CUSTOMER_PORTAL_ROOT } from "@/utils";
import { call, SidebarItem, toast } from "frappe-ui";
import {
  GettingStartedBanner,
  HelpModal,
  IntermediateStepModal,
  minimize,
  showHelpModal,
  TrialBanner,
  useOnboarding,
} from "@framework/ui";

import { HelpIcon } from "frappe-ui/icons";
import { computed, h, markRaw, onMounted, ref } from "vue";
import { useThemeMenuItem } from "@helpdesk/shared/themeMenu";
import { useRouter } from "vue-router";
import AppSidebar from "./AppSidebar.vue";
import NoticeStack from "./NoticeStack.vue";
import TrialCard from "./TrialCard.vue";
import { showShortcutsModal } from "./layoutSettings";

import { useShortcut } from "@helpdesk/shared/shortcuts";
import { __ } from "@/translation";
import Globe from "~icons/lucide/globe";
import LucideKeyboard from "~icons/lucide/keyboard";
import LucideMail from "~icons/lucide/mail";
import MailOpen from "~icons/lucide/mail-open";
import MessageCircle from "~icons/lucide/message-circle";
import Ticket from "~icons/lucide/ticket";
import Timer from "~icons/lucide/timer";
import UserPen from "~icons/lucide/user-pen";
import LucideUserPlus from "~icons/lucide/user-plus";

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
      label: __("Help center"),
      icon: "lucide-graduation-cap",
      condition: () => isOnboardingStepsCompleted.value,
      onClick: () => {
        showHelpModal.value = minimize.value ? true : !showHelpModal.value;
        minimize.value = !showHelpModal.value;
      },
    },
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

const logo = h(
  HDLogo,
  {
    class: "h-12 w-12",
  },
  null
);

const showOnboardingBanner = computed(() => {
  return !isOnboardingStepsCompleted?.value && authStore.isManager;
});

const steps = [
  {
    name: "setup_email_account",
    title: __("Connect your support email"),
    completed: false,
    icon: markRaw(LucideMail),
    onClick: () => {
      minimize.value = true;
      showSettingsModal.value = true;
      setActiveSettingsTab("Email Accounts");
    },
  },
  {
    name: "invite_agents",
    title: __("Invite agents"),
    completed: false,
    icon: markRaw(LucideUserPlus),
    onClick: () => {
      minimize.value = true;
      showSettingsModal.value = true;
      setActiveSettingsTab("Invite Agents");
    },
  },
  {
    name: "setup_sla",
    title: __("Setup SLA"),
    completed: false,
    icon: markRaw(Timer),
    onClick: () => {
      setActiveSettingsTab("SLA Policies");
      showSettingsModal.value = true;
      minimize.value = true;
    },
  },
  {
    name: "create_first_ticket",
    title: __("Create a ticket"),
    completed: false,
    icon: markRaw(Ticket),
    onClick: () => {
      router.push({ name: "TicketAgentNew" });
      minimize.value = true;
    },
  },
  {
    name: "assign_to_agent",
    title: __("Assign a ticket to an agent"),
    completed: false,
    dependsOn: "create_first_ticket",
    icon: markRaw(UserPen),
    onClick: async () => {
      await handleFirstTicketNavigation();
      showAssignmentModal.value = true;
      minimize.value = true;
    },
  },
  {
    name: "reply_on_ticket",
    title: __("Reply on a ticket"),
    completed: false,
    dependsOn: "create_first_ticket",
    icon: markRaw(MailOpen),
    onClick: async () => {
      await handleFirstTicketNavigation();
      showEmailBox.value = true;
      showCommentBox.value = false;
      minimize.value = true;
    },
  },
  {
    name: "comment_on_ticket",
    title: __("Add a comment on a ticket"),
    completed: false,
    dependsOn: "create_first_ticket",
    icon: markRaw(MessageCircle),
    onClick: async () => {
      await handleFirstTicketNavigation();
      showCommentBox.value = true;
      showEmailBox.value = false;
      minimize.value = true;
    },
  },
  {
    name: "first_article",
    title: __("Create an article"),
    completed: false,
    icon: markRaw(ArticleIcon),
    onClick: async () => {
      const generalCategory = await getGeneralCategory();
      router.push({
        name: "NewArticle",
        query: {
          title: __("General"),
        },
        params: { id: generalCategory },
      });
      minimize.value = true;
    },
  },
  {
    name: "add_invite_contact",
    title: __("Create & invite a contact"),
    completed: false,
    icon: markRaw(InviteCustomer),
    onClick: () => {
      minimize.value = true;
      currentStep.value = {
        title: __("Create & invite a contact"),
        buttonLabel: __("Create"),
        videoURL: "/assets/helpdesk/desk/videos/createInviteContact.mp4",
        onClick: async () => {
          showIntermediateModal.value = false;
          router.push({ name: "ContactList" });
          showNewContactModal.value = true;
        },
      };
      showIntermediateModal.value = true;
    },
  },
  {
    name: "explore_customer_portal",
    title: __("Explore customer portal"),
    completed: false,
    icon: markRaw(Globe),
    onClick: () => {
      window.open(CUSTOMER_PORTAL_ROOT, "_blank");
      updateOnboardingStep?.("explore_customer_portal");
      minimize.value = true;
    },
  },
];

const articles = ref([
  {
    title: __("Introduction"),
    opened: false,
    subArticles: [
      { name: "introduction", title: __("Introduction") },
      { name: "setting-up", title: __("Setting up") },
    ],
  },
  {
    title: __("Getting Started"),
    opened: false,
    subArticles: [
      {
        name: "lesson-1-your-first-ticket",
        title: __("Creating a ticket"),
      },
      {
        name: "lesson-2understanding-ticket-view",
        title: __("Understanding ticket view"),
      },
      {
        name: "lesson-3-agents-teams",
        title: __("Agents & Teams"),
      },
      {
        name: "customers-contacts",
        title: __("Customers & Contacts"),
      },
      {
        name: "lesson-4-knowledge-base",
        title: __("Knowledge Base"),
      },
      {
        name: "customer-portal",
        title: __("Customer Portal"),
      },
    ],
  },
  {
    title: __("Masters"),
    opened: false,
    subArticles: [
      { name: "ticket", title: __("Ticket") },
      { name: "agent", title: __("Agent") },
      { name: "team", title: __("Team") },
      { name: "contact", title: __("Contact") },
      { name: "customer", title: __("Customer") },
      { name: "knowledge-base", title: __("Knowledge Base") },
      { name: "saved-replies", title: __("Saved Replies") },
      { name: "service-level-agreement", title: __("Service Level Agreement") },
      { name: "ticket-type", title: __("Ticket Type") },
      { name: "ticket-priority", title: __("Ticket Priority") },
    ],
  },
  {
    title: __("Customizations"),
    opened: false,
    subArticles: [
      { name: "custom-actions", title: __("Custom Actions") },
      { name: "field-dependency", title: __("Field Dependency") },
      { name: "custom-views", title: __("Custom Views") },
      {
        name: "settings",
        title: __("Settings"),
      },
    ],
  },
  {
    title: __("Frappe Helpdesk Mobile"),
    opened: false,
    subArticles: [
      { name: "pwa-installation", title: __("Mobile App Installation") },
    ],
  },
]);

const showIntermediateModal = ref(false);
const currentStep = ref({});

const { isOnboardingStepsCompleted, setUp, updateOnboardingStep } =
  useOnboarding("helpdesk") ?? {};

async function handleFirstTicketNavigation() {
  const ticket = await getFirstTicket();

  if (!ticket) {
    router.push({ name: "TicketAgentNew" });
    updateOnboardingStep?.("create_first_ticket", false); // reset the step as first ticket is not created
    toast.error(
      __("Please create a new ticket to proceed with the next step.")
    );
    return;
  }

  router.push({
    name: "TicketAgent",
    params: { ticketId: ticket },
  });
}

async function getFirstTicket() {
  let cachedTicket = localStorage.getItem("firstTicket");
  const ticket = await call("helpdesk.api.onboarding.get_first_ticket", {
    ticket: cachedTicket,
  });
  if (ticket) {
    localStorage.setItem("firstTicket", ticket);
  } else {
    localStorage.removeItem("firstTicket");
  }
  return ticket;
}

async function getGeneralCategory() {
  let generalCategory = localStorage.getItem("generalCategoryId");
  if (!generalCategory) {
    generalCategory = await call(
      "helpdesk.api.onboarding.get_general_category_id"
    );
    if (!generalCategory) return;
    localStorage.setItem("generalCategoryId", generalCategory);
  }
  return generalCategory;
}

function setUpOnboarding() {
  if (!authStore.isManager) return;
  setUp?.(steps);
  useShortcut({ key: "h", meta: true }, () => {
    showHelpModal.value = !showHelpModal.value;
  });
}

onMounted(() => {
  setUpOnboarding();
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
