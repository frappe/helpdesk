import { computed, h, markRaw, ref } from "vue";
import Agents from "./Agents.vue";
import EmailConfig from "./EmailConfig.vue";
import BlockedSenders from "./BlockedSenders.vue";
import LucideBan from "~icons/lucide/ban";
import TeamsConfig from "./Teams/TeamsConfig.vue";
import Sla from "./Sla/Sla.vue";
import HolidayList from "./Holiday/Holiday.vue";
import WorkingHours from "./WorkingHours/WorkingHours.vue";
import FieldDependencyConfig from "./FieldDependency/FieldDependencyConfig.vue";
import InviteAgents from "./InviteAgents.vue";
import LucideMail from "~icons/lucide/mail";
import LucideMailOpen from "~icons/lucide/mail-open";
import LucideUser from "~icons/lucide/user";
import LucideUserPlus from "~icons/lucide/user-plus";
import LucideUsers from "~icons/lucide/users";
import ShieldCheck from "~icons/lucide/shield-check";
import Briefcase from "~icons/lucide/briefcase";
import LucideClock from "~icons/lucide/clock";
import AssignmentRules from "./Assignment Rules/AssignmentRules.vue";
import Settings from "~icons/lucide/settings-2";
import {
  ERPNextSettingsIcon,
  FieldDependencyIcon,
  PhoneIcon,
  SlidersIcon,
} from "@/components/icons";
import ERPNextIntegrationSettings from "@/components/erpnext-integration/ERPNextIntegrationSettings.vue";
import TelephonyPage from "./Telephony/TelephonyPage.vue";
import WhatsApp from "./WhatsApp/WhatsApp.vue";
import { isWhatsAppInstalled } from "@/components/whatsapp/conversationTab";
import WhatsAppIcon from "@/components/whatsapp/WhatsAppIcon.vue";
import { EmailNotifications } from "./EmailNotifications";
import { __ } from "@/translation";
import SavedReplies from "./SavedReplies/SavedReplies.vue";
import { Avatar } from "frappe-ui";
import { useAuthStore } from "@/stores/auth";
import General from "./General/General.vue";
import KnowledgeBase from "./KnowledgeBase/KnowledgeBase.vue";
import WebsiteImport from "./WebsiteImport/WebsiteImport.vue";
import PortalPermissions from "./Customers/PortalPermissions.vue";
import LucideUserCog from "~icons/lucide/user-cog";
import LucideBookOpen from "~icons/lucide/book-open";
import SettingsGear from "~icons/lucide/settings";
import ZapIcon from "~icons/lucide/zap";
import ProfilePage from "./Profile/ProfilePage.vue";
import Preferences from "./Preferences/Preferences.vue";
import CloudPanel from "./CloudSettings/CloudPanel.vue";
import { isCloudSettingsAvailable } from "@/composables/fc";
import type { CloudSettingsPanel } from "@frappe/cloud-sdk";
import LucideCreditCard from "~icons/lucide/credit-card";
import LucideStore from "~icons/lucide/store";
import LucideGlobe from "~icons/lucide/globe";
import LucideBolt from "~icons/lucide/bolt";
import FlowSettings from "./FlowSettings.vue";
import { isFlowEnabled } from "@framework/ui";
import type { FlowSettingsPanelName } from "@framework/ui/FlowSettings";
import LucideBox from "~icons/lucide/box";
import LucideBot from "~icons/lucide/bot";
import LucideDatabase from "~icons/lucide/database";
import LucideSlidersVertical from "~icons/lucide/sliders-vertical";
import LucidePlug from "~icons/lucide/plug";

export const showSettingsModal = ref(false);

const cloudPanel = (panel: CloudSettingsPanel) =>
  markRaw(() => h(CloudPanel, { panel }));
const CloudBilling = cloudPanel("billing");
const CloudMarketplace = cloudPanel("marketplace");
const CloudDomains = cloudPanel("domains");
const CloudAdvanced = cloudPanel("advanced");

const flowPanel = (panel: FlowSettingsPanelName, title?: string) =>
  markRaw(() => h(FlowSettings, { panel, title: title && __(title) }));
const FlowModels = flowPanel("models");
const FlowAgents = flowPanel("agents", "AI agents");
const FlowKnowledge = flowPanel("knowledge");
const FlowAdvanced = flowPanel("advanced");
const FlowSetup = flowPanel("setup");
// until Flow is set up, only Set up shows: the other pages need a model to work with
const flowOn = () => isFlowEnabled().value === true;

const auth = useAuthStore();

export const tabs = computed(() => {
  const _tabs = [
    {
      label: __("My settings"),
      hideLabel: true,
      noborder: true,
      items: [
        {
          label: __("Profile"),
          icon: h(Avatar, {
            image: auth.userImage,
            label: auth.userName,
            size: "xs",
          }),
          component: markRaw(ProfilePage),
        },
        {
          label: __("Preferences"),
          icon: markRaw(SlidersIcon),
          component: markRaw(Preferences),
        },
      ],
    },
    {
      label: __("Email Settings"),
      condition: () => auth.isAdmin || auth.isManager,
      items: [
        {
          label: __("Email Accounts"),
          icon: markRaw(LucideMail),
          component: markRaw(EmailConfig),
        },
        {
          label: __("Email Notifications"),
          icon: markRaw(LucideMailOpen),
          component: markRaw(EmailNotifications),
        },
        {
          label: __("Blocked Senders"),
          icon: markRaw(LucideBan),
          component: markRaw(BlockedSenders),
        },
      ],
    },
    {
      label: __("Flow AI"),
      // Flow's records are site-wide, so only System Managers see them
      condition: () => auth.isAdmin,
      items: [
        {
          label: __("Set up"),
          icon: markRaw(LucidePlug),
          component: FlowSetup,
          condition: () => !flowOn(),
        },
        {
          label: __("Models"),
          icon: markRaw(LucideBox),
          component: FlowModels,
          condition: flowOn,
        },
        {
          // not "Agents": setActiveSettingsTab finds items by label
          label: __("AI agents"),
          icon: markRaw(LucideBot),
          component: FlowAgents,
          condition: flowOn,
        },
        {
          label: __("Knowledge"),
          icon: markRaw(LucideDatabase),
          component: FlowKnowledge,
          condition: flowOn,
        },
        {
          label: __("Advanced"),
          icon: markRaw(LucideSlidersVertical),
          component: FlowAdvanced,
          condition: flowOn,
        },
      ],
    },
    {
      label: __("App Settings"),
      items: [
        {
          label: __("General"),
          icon: markRaw(SettingsGear),
          component: markRaw(General),
          condition: () => auth.isAdmin,
        },
        {
          label: __("Agents"),
          icon: markRaw(LucideUser),
          component: markRaw(Agents),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Invite Agents"),
          icon: markRaw(LucideUserPlus),
          component: markRaw(InviteAgents),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Teams"),
          icon: markRaw(LucideUsers),
          component: markRaw(TeamsConfig),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("SLA Policies"),
          icon: markRaw(ShieldCheck),
          component: markRaw(Sla),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Working Hours"),
          icon: markRaw(LucideClock),
          component: markRaw(WorkingHours),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Business Holidays"),
          icon: markRaw(Briefcase),
          component: markRaw(HolidayList),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Assignment Rules"),
          icon: markRaw(h(Settings, { class: "rotate-90" })),
          component: markRaw(AssignmentRules),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Field Dependencies"),
          icon: markRaw(FieldDependencyIcon),
          component: markRaw(FieldDependencyConfig),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("Saved Replies"),
          icon: markRaw(ZapIcon),
          component: markRaw(SavedReplies),
        },
      ],
    },
    {
      label: __("Customer Portal"),
      condition: () => auth.isAdmin || auth.isManager,
      items: [
        {
          label: __("Portal Settings"),
          icon: markRaw(LucideUserCog),
          component: markRaw(PortalPermissions),
        },
        {
          label: __("Knowledge Base"),
          icon: markRaw(LucideBookOpen),
          component: markRaw(KnowledgeBase),
        },
        {
          label: __("Docs sync"),
          icon: markRaw(LucideGlobe),
          component: markRaw(WebsiteImport),
        },
      ],
    },
    {
      label: __("Integrations"),
      items: [
        {
          label: __("Telephony"),
          icon: markRaw(PhoneIcon),
          component: markRaw(TelephonyPage),
        },
        {
          label: __("ERPNext"),
          icon: markRaw(ERPNextSettingsIcon),
          component: markRaw(ERPNextIntegrationSettings),
          condition: () => auth.isAdmin || auth.isManager,
        },
        {
          label: __("WhatsApp"),
          icon: markRaw(WhatsAppIcon),
          component: markRaw(WhatsApp),
          condition: () => auth.isAdmin && isWhatsAppInstalled(),
        },
      ],
    },
    {
      label: __("Frappe Cloud"),
      condition: () => isCloudSettingsAvailable(),
      items: [
        {
          label: __("Billing"),
          icon: markRaw(LucideCreditCard),
          component: CloudBilling,
        },
        {
          label: __("Marketplace"),
          icon: markRaw(LucideStore),
          component: CloudMarketplace,
        },
        {
          label: __("Domains"),
          icon: markRaw(LucideGlobe),
          component: CloudDomains,
        },
        {
          label: __("Advanced"),
          icon: markRaw(LucideBolt),
          component: CloudAdvanced,
        },
      ],
    },
  ];

  return _tabs.filter((tab) => {
    if (tab.condition && !tab.condition()) return false;
    if (tab.items) {
      tab.items = tab.items.filter((item) => {
        if (item.condition && !item.condition()) return false;
        return true;
      });
    }
    return true;
  });
});

export const activeTab = ref(tabs.value[0].items[0]);

// A tab switch asked while a form has unsaved changes; SettingsModal asks before it runs.
export const pendingTabSwitch = ref<(() => void) | null>(null);

export const disableSettingModalOutsideClick = ref(false);

type TabName =
  | "Profile"
  | "Preferences"
  | "Email Accounts"
  | "Email Notifications"
  | "General"
  | "Knowledge Base"
  | "Portal Settings"
  | "Docs sync"
  | "Agents"
  | "Invite Agents"
  | "Teams"
  | "SLA Policies"
  | "Working Hours"
  | "Business Holidays"
  | "Assignment Rules"
  | "Field Dependencies"
  | "Telephony"
  | "ERPNext"
  | "WhatsApp"
  | "Saved Replies"
  | "Billing"
  | "Models";

/** `then` runs after the switch, e.g. to open a record; with it, a form with unsaved changes asks first. */
export const setActiveSettingsTab = (tabName: TabName, then?: () => void) => {
  const go = () => {
    activeTab.value =
      (tabName &&
        tabs.value
          .map((tab) => tab.items)
          .flat()
          .find((tab) => tab.label == __(tabName))) ||
      tabs.value[0].items[0];
    then?.();
  };
  if (then && disableSettingModalOutsideClick.value)
    pendingTabSwitch.value = go;
  else go();
};

export function openBillingSettings() {
  setActiveSettingsTab("Billing");
  showSettingsModal.value = true;
}

export function openDocsSync() {
  setActiveSettingsTab("Docs sync");
  showSettingsModal.value = true;
}
