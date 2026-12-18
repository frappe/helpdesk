<template>
  <div
    ref="panelRef"
    class="relative flex min-h-0 flex-1 flex-col"
    :style="{ '--composer-reserve': `${composerReserve}px` }"
  >
    <Tabs
      :modelValue="activeTab"
      @update:modelValue="changeTabTo"
      class="flex flex-1 flex-col overflow-hidden"
    >
      <!-- the row carries the underline so it runs beneath the actions too -->
      <div
        class="flex shrink-0 items-center gap-2 border-b border-outline-gray-1 px-5"
      >
        <TabList size="md" class="flex-1 !border-b-0 py-1.5">
          <TabTrigger
            v-for="tab in tabs"
            :key="tab.value"
            :value="tab.value"
            :label="tab.label"
            :icon-left="tab.iconLeft"
          >
            <template
              v-if="tab.value === 'task' && ticketTasks.open.value"
              #suffix
            >
              <Badge :label="String(ticketTasks.open.value)" size="sm" />
            </template>
          </TabTrigger>
        </TabList>
        <TicketCallActions v-if="activeTab === 'call'" />
      </div>
      <TabPanel
        v-for="tab in tabs"
        :key="tab.value"
        :value="tab.value"
        class="min-h-0 flex-1 flex-col overflow-auto data-[state=active]:flex"
      >
        <TicketAnalyticsTab v-if="tab.value === 'analytics'" />
        <TicketTasksTab v-else-if="tab.value === 'task'" />
        <WhatsAppConversation
          v-else-if="tab.value === 'whatsapp'"
          :whatsapp="whatsapp"
          @reply="(message) => communicationAreaRef?.replyToWhatsApp(message)"
        />
        <TicketTimeline
          v-else
          :ticket-id="String(ticket.doc?.name)"
          :tab="tab.value"
          :tab-label="tab.label"
          @email:reply="(e) => communicationAreaRef?.replyToEmail(e)"
        />
      </TabPanel>
    </Tabs>
    <!-- The composer floats over the thread instead of taking a row in it, so
         opening or resizing it never reflows the timeline. -->
    <div ref="composerRef" class="absolute inset-x-0 bottom-0 z-10">
      <CommunicationArea
        ref="communicationAreaRef"
        :ticketId="String(ticket.doc?.name)"
        :whatsapp="isWhatsApp ? whatsapp : null"
        :conversation="activeTab === 'whatsapp'"
        :key="ticket.doc?.name"
        @update="reloadTicketFeed(String(ticket.doc?.name))"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import CommunicationArea from "@/components/communication-area/CommunicationArea.vue";
import { ActivityIcon, CommentIcon, PhoneIcon } from "@/components/icons";
import TicketAnalyticsTab from "@/components/ticket-agent/analytics/TicketAnalyticsTab.vue";
import TicketTasksTab from "@/components/ticket-agent/tasks/TicketTasksTab.vue";
import TicketCallActions from "@/components/ticket/TicketCallActions.vue";
import { withConversationTab } from "@/components/whatsapp/conversationTab";
import { useTicketWhatsApp } from "@/components/whatsapp/useTicketWhatsApp";
import WhatsAppConversation from "@/components/whatsapp/WhatsAppConversation.vue";
import { useActiveTabManager } from "@/composables/useActiveTabManager";
import { reloadTicketFeed } from "@/composables/useTicket";
import {
  TicketTasksSymbol,
  useTicketTasks,
} from "@/composables/useTicketTasks";
import { useTelephonyStore } from "@/stores/telephony";
import { __ } from "@/translation";
import { TabObject, TicketSymbol } from "@/types";
import { useElementSize } from "@vueuse/core";
import { Badge, TabList, TabPanel, TabTrigger, Tabs } from "frappe-ui";
import { storeToRefs } from "pinia";
import {
  computed,
  ComputedRef,
  inject,
  nextTick,
  onBeforeUnmount,
  provide,
  ref,
  useTemplateRef,
  watch,
} from "vue";
import LucideChartNoAxesColumn from "~icons/lucide/chart-no-axes-column";
import LucideListChecks from "~icons/lucide/list-checks";
import TicketTimeline from "./timeline/TicketTimeline.vue";

const ticket = inject(TicketSymbol)!;
const ticketTasks = useTicketTasks(
  computed(() => String(ticket.value.doc?.name || ""))
);
provide(TicketTasksSymbol, ticketTasks);

const communicationAreaRef = ref<InstanceType<typeof CommunicationArea> | null>(
  null
);
const panelRef = useTemplateRef<HTMLElement>("panelRef");
const composerRef = useTemplateRef<HTMLElement>("composerRef");
// the thread keeps room under its last row for the composer; the room eases
// toward the composer's height so a jump (popping out, docking) slides instead
const { height: composerHeight } = useElementSize(composerRef);
const composerReserve = ref(0);
let easing = 0;
watch(composerHeight, (target) => {
  cancelAnimationFrame(easing);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!composerReserve.value || reduced) {
    composerReserve.value = target;
    return;
  }
  // whole pixels, so the scroll correction (which the browser rounds) keeps up exactly
  const step = () => {
    const goal = Math.round(composerHeight.value);
    const gap = goal - composerReserve.value;
    composerReserve.value =
      Math.abs(gap) <= 1
        ? goal
        : composerReserve.value + (Math.round(gap * 0.3) || Math.sign(gap));
    if (composerReserve.value !== goal) {
      easing = requestAnimationFrame(step);
    }
  };
  easing = requestAnimationFrame(step);
});
onBeforeUnmount(() => cancelAnimationFrame(easing));

// Hold the thread still when the reserve changes. The browser may already clamp
// the scroll, so correct by how far the rows actually moved, not by the delta.
watch(composerReserve, async (_, previous) => {
  if (!previous) return;
  const scroller = panelRef.value?.querySelector<HTMLElement>(
    "[role='tabpanel'][data-state='active'] .activity-timeline"
  );
  const anchor = scroller?.firstElementChild;
  if (!scroller || !anchor) return;
  const before = anchor.getBoundingClientRect().top;
  await nextTick();
  scroller.scrollTop += anchor.getBoundingClientRect().top - before;
});

const telephonyStore = useTelephonyStore();
const { isCallingEnabled } = storeToRefs(telephonyStore);

const isWhatsApp = computed(() => ticket.value.doc?.source === "WhatsApp");
const whatsapp = useTicketWhatsApp(() => ticket.value.doc);

const tabs: ComputedRef<TabObject[]> = computed(() => {
  const _tabs: TabObject[] = withConversationTab(
    [
      {
        value: "activity",
        label: __("Activity"),
        iconLeft: ActivityIcon,
      },
      {
        value: "comment",
        label: __("Comments"),
        iconLeft: CommentIcon,
      },
      {
        value: "task",
        label: __("Tasks"),
        iconLeft: LucideListChecks,
      },
    ],
    isWhatsApp.value
  );

  if (isCallingEnabled.value) {
    _tabs.push({
      value: "call",
      label: __("Calls"),
      iconLeft: PhoneIcon,
    });
  }
  _tabs.push({
    value: "analytics",
    label: __("Analytics"),
    iconLeft: LucideChartNoAxesColumn,
  });
  return _tabs;
});

const { activeTab, changeTabTo } = useActiveTabManager(tabs);
</script>
