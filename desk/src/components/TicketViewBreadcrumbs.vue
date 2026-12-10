<template>
  <ViewBreadcrumbs
    :label="__('Tickets')"
    route-name="TicketsAgent"
    :options="dropdownOptions"
    :dropdown-actions="(view) => viewActions(view, viewDialogConfig)"
    :current-view="currentView"
  />
  <ViewModal
    v-if="viewDialogConfig.show"
    v-model="viewDialogConfig"
    @update="
      (view, action) => handleView(view, action, viewDialogConfig, getList)
    "
  />
</template>

<script setup lang="ts">
import ViewBreadcrumbs from "@/components/ViewBreadcrumbs.vue";
import ViewModal from "@/components/ViewModal.vue";
import {
  currentView as activeTicketView,
  useView,
} from "@/composables/useView";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { View } from "@/types";
import { computed, ref } from "vue";
import { useRouter } from "vue-router";

const props = defineProps<{
  currentView: { label: string; icon: any };
  /** The ticket list a new view is saved from; without it views can't be created. */
  getList?: () => any;
}>();

const router = useRouter();
const authStore = useAuthStore();
const {
  getCurrentUserViews,
  publicViews,
  pinnedViews,
  standardViews,
  viewActions,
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

  // Saved Views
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
</script>
