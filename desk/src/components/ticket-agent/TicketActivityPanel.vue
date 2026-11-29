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
          />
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
        :to-emails="[ticket.doc?.raised_by]"
        :key="ticket.doc?.name"
        @update="reloadTicketFeed(String(ticket.doc?.name))"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import CommunicationArea from "@/components/communication-area/CommunicationArea.vue";
import {
  ActivityIcon,
  CommentIcon,
  EmailIcon,
  PhoneIcon,
} from "@/components/icons";
import TicketAnalyticsTab from "@/components/ticket-agent/analytics/TicketAnalyticsTab.vue";
import TicketCallActions from "@/components/ticket/TicketCallActions.vue";
import { useActiveTabManager } from "@/composables/useActiveTabManager";
import { reloadTicketFeed } from "@/composables/useTicket";
import { useTelephonyStore } from "@/stores/telephony";
import { __ } from "@/translation";
import { TabObject, TicketSymbol } from "@/types";
import { useElementSize } from "@vueuse/core";
import { TabList, TabPanel, TabTrigger, Tabs } from "frappe-ui";
import { storeToRefs } from "pinia";
import { computed, ComputedRef, inject, ref, useTemplateRef, watch } from "vue";
import LucideChartNoAxesColumn from "~icons/lucide/chart-no-axes-column";
import TicketTimeline from "./timeline/TicketTimeline.vue";

const ticket = inject(TicketSymbol)!;

const communicationAreaRef = ref<InstanceType<typeof CommunicationArea> | null>(
  null
);
const panelRef = useTemplateRef<HTMLElement>("panelRef");
const composerRef = useTemplateRef<HTMLElement>("composerRef");
const { height: composerHeight } = useElementSize(composerRef);

const composerReserve = ref(0);
watch(
  [composerHeight, () => communicationAreaRef.value?.isResizing],
  ([height, resizing]) => {
    if (!resizing) composerReserve.value = height as number;
  },
  { immediate: true }
);

watch(
  composerReserve,
  (height, previous) => {
    if (!previous) return;
    const scroller = panelRef.value?.querySelector<HTMLElement>(
      "[role='tabpanel'][data-state='active'] .activity-timeline"
    );
    if (scroller) scroller.scrollTop -= height - previous;
  },
  { flush: "post" }
);

const telephonyStore = useTelephonyStore();
const { isCallingEnabled } = storeToRefs(telephonyStore);

const tabs: ComputedRef<TabObject[]> = computed(() => {
  const _tabs: TabObject[] = [
    {
      value: "activity",
      label: __("Activity"),
      iconLeft: ActivityIcon,
    },
    {
      value: "email",
      label: __("Emails"),
      iconLeft: EmailIcon,
    },
    {
      value: "comment",
      label: __("Comments"),
      iconLeft: CommentIcon,
    },
  ];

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
