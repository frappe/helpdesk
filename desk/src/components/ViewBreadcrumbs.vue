<template>
  <div class="flex items-center">
    <router-link
      :to="{ name: routeName }"
      class="ps-0 pe-0.5 py-1 text-lg-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3 text-ink-gray-5 hover:text-ink-gray-7 flex items-center justify-center"
    >
      {{ isMobileView ? "..." : label }}
    </router-link>
    <span class="ms-0.5 me-1 text-base text-ink-gray-4" aria-hidden="true">
      /
    </span>
    <Dropdown v-model:open="isOpen" :options="dropdownOptions">
      <template #default="{ open }">
        <Button variant="ghost" class="max-w-[200px] sm:max-w-none">
          <span class="text-lg-medium text-nowrap truncate">{{
            currentView.label
          }}</span>
          <template #prefix>
            <component
              :is="currentView.icon"
              class="flex size-4 shrink-0 items-center justify-center"
            />
          </template>
          <template #suffix>
            <component
              :is="open ? LucideChevronUp : LucideChevronDown"
              class="h-4 text-ink-gray-8"
            />
          </template>
        </Button>
      </template>

      <template #item-prefix="{ item }">
        <Icon
          v-if="item.icon"
          :icon="item.icon"
          class="h-4 w-4 flex-shrink-0 text-ink-gray-7"
          aria-hidden="true"
        />
      </template>

      <template #item-label="{ item }">
        <div class="flex items-center min-w-0 max-w-[50vw]">
          <span class="truncate">{{ item.label }}</span>
          <Badge
            v-if="item.is_standard"
            class="ms-1 flex-shrink-0"
            size="sm"
            label="Standard"
          />
        </div>
      </template>
      <template #item-suffix="{ item }">
        <div
          v-if="item.name"
          class="flex items-center justify-end gap-2 min-w-11"
        >
          <LucideCheck
            v-if="isCurrentView(item)"
            class="size-4 text-ink-gray-7"
          />
          <!-- -my-0.5: at its full height the button would make the row 4px
               taller than the rows without one -->
          <Dropdown side="right" align="start" :options="viewActions(item)">
            <template #default="{ open }">
              <Button
                variant="ghost"
                class="kebab-btn !-my-0.5 !size-5 ms-0 !rounded-2"
                :class="open ? 'inline-flex' : 'hidden'"
                icon="lucide-more-horizontal"
                @click.stop
              />
            </template>
          </Dropdown>
        </div>
      </template>
    </Dropdown>
    <ViewModal
      v-if="viewDialogConfig.show"
      v-model="viewDialogConfig"
      @update="
        (view, action) => handleView(view, action, viewDialogConfig, getList)
      "
    />
  </div>
</template>

<script setup lang="ts">
import LucideChevronUp from "~icons/lucide/chevron-up";
import LucideChevronDown from "~icons/lucide/chevron-down";
import LucideCheck from "~icons/lucide/check";
import Icon from "@helpdesk/shared/Icon.vue";
import ViewModal from "@/components/ViewModal.vue";
import { useScreenSize } from "@/composables/screen";
import {
  currentView as activeTicketView,
  useView,
} from "@/composables/useView";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { View } from "@/types";
import { Badge, Dropdown } from "frappe-ui";
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

const props = defineProps<{
  routeName: string;
  label: string;
  currentView: { label: string; icon: any };
  /** The ticket list a new view is saved from; without it views can't be created. */
  getList?: () => any;
}>();

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const { isMobileView } = useScreenSize();
const isOpen = ref(false);
const {
  getCurrentUserViews,
  publicViews,
  pinnedViews,
  standardViews,
  viewActions: getViewActions,
  handleView,
  resetViewDialog,
} = useView("HD Ticket");

const viewDialogConfig = ref({
  show: false,
  view: { label: "", icon: "", name: "" },
  mode: "create",
});

const dropdownOptions = computed(() => {
  const defaultViews = [
    {
      label: __("List View"),
      icon: "lucide-text-align-justify",
      onClick: () => router.push({ name: "TicketsAgent" }),
    },
  ];
  // a System Manager gets into the desk without being an agent
  if (authStore.isAgent) {
    defaultViews.push({
      label: __("Suspended emails"),
      icon: "lucide-mail-warning",
      onClick: () => router.push({ name: "SuspendedEmails" }),
    });
  }
  const items: any[] = [{ group: __("Default Views"), options: defaultViews }];

  if (getCurrentUserViews.value?.length !== 0) {
    items.push({
      group: __("Saved Views"),
      options: parseViews(getCurrentUserViews.value),
    });
  }
  if (pinnedViews.value?.length !== 0) {
    items.push({
      group: __("Private Views"),
      options: parseViews(pinnedViews.value),
    });
  }

  const allPublicViews = [
    ...(standardViews.value || []),
    ...(publicViews.value || []),
  ];
  const uniquePublicViews = Array.from(
    new Map(allPublicViews.map((v) => [v.name, v])).values()
  );
  items.push({
    group: __("Public Views"),
    options: parseViews(uniquePublicViews),
  });

  if (props.getList) {
    items.push({
      group: __("Create View"),
      hideLabel: true,
      options: [
        {
          label: __("Create View"),
          icon: "lucide-plus",
          onClick: () => {
            resetViewDialog(viewDialogConfig.value);
            viewDialogConfig.value.show = true;
          },
        },
      ],
    });
  }

  return items;
});

function parseViews(views: View[]) {
  return views?.map((view) => ({
    ...view,
    onClick: () => {
      activeTicketView.value = { label: view.label, icon: view.icon };
      router.push({ name: view.route_name, query: { view: view.name } });
    },
  }));
}

// Every kebab action opens a dialog, and popovers paint above dialogs, so this
// menu has to close itself first or it covers what it just opened.
const viewActions = (item: View) =>
  getViewActions(item, viewDialogConfig.value).map((group) => ({
    ...group,
    options: group.options.map((option) => ({
      ...option,
      onClick: () => {
        isOpen.value = false;
        option.onClick?.();
      },
    })),
  }));

const isCurrentView = (item: View) => {
  if (!route.query.view) return false;
  return item.name === route.query.view;
};
</script>

<style>
/* inline-flex, not block: the button centres its icon with flex */
[data-slot="item"][data-highlighted] .kebab-btn,
[data-slot="item"][data-state="checked"] .kebab-btn {
  display: inline-flex;
}

/* --fade-top / --fade-bottom + scroll-fade keyframes live in src/index.css */
[data-slot="group"]:has(.kebab-btn) {
  @apply sm:max-h-80 max-h-40 overflow-y-auto overscroll-contain;
  -webkit-mask-image: linear-gradient(
    to bottom,
    black calc(100%),
    transparent 100%
  );
  mask-image: linear-gradient(to bottom, black calc(100%), transparent 100%);
  animation: scroll-fade linear both;
  animation-timeline: scroll(self);
}

/* keep the group label pinned while its items scroll */
[data-slot="group"]:has(.kebab-btn) [data-slot="group-label"] {
  @apply sticky -top-[6px] z-10 bg-surface-elevation-2;
}
</style>
