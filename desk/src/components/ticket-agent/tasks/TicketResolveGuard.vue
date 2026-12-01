<template>
  <OpenTasksDialog
    v-if="configStore.allowResolutionWithOpenTasks"
    v-model="showDialog"
    :title="__('Resolve with {0} open tasks?', [openTasks.length])"
    :message="
      __(
        'These tasks are not done. #{0} will move to {1} and the tasks stay as they are.',
        [ticketId, __(pendingStatus)]
      )
    "
    :tasks="openTasks"
    icon="lucide-circle-alert"
    :checkbox-label="__('Also cancel the open tasks')"
    :confirm-label="__('Resolve anyway')"
    :on-confirm="resolveAnyway"
  />
  <OpenTasksDialog
    v-else
    v-model="showDialog"
    :title="__('This ticket has {0} open tasks', [openTasks.length])"
    :message="
      __('Close or cancel these tasks before you set #{0} to {1}.', [
        ticketId,
        __(pendingStatus),
      ])
    "
    :tasks="openTasks"
    icon="lucide-triangle-alert"
    :hint="
      __(
        'An admin can allow resolving with open tasks in Settings, Ticket settings.'
      )
    "
    :hide-cancel="!canViewTasks"
    :confirm-label="canViewTasks ? __('View tasks') : __('Got it')"
    :on-confirm="acknowledge"
  />
</template>

<script setup lang="ts">
import { reloadTicket } from "@/composables/useTicket";
import {
  callTaskApi,
  getTaskSummary,
  OpenTask,
  reloadTicketTasks,
} from "@/composables/useTicketTasks";
import { useConfigStore } from "@/stores/config";
import { useTicketStatusStore } from "@/stores/ticketStatus";
import { __ } from "@/translation";
import { HDTicketStatus } from "@/types/doctypes";
import { ref } from "vue";
import OpenTasksDialog from "./OpenTasksDialog.vue";

const props = defineProps<{
  ticketId: string | number;
  currentStatus: string;
  submitStatus: (status: string) => void;
  /** Whether a Tasks tab exists to send the agent to. */
  canViewTasks?: boolean;
}>();

const emit = defineEmits<{ viewTasks: [] }>();

const configStore = useConfigStore();
const ticketStatusStore = useTicketStatusStore();
const showDialog = ref(false);
const openTasks = ref<OpenTask[]>([]);
const pendingStatus = ref("");

/** Sets the status, first listing open tasks when it would resolve the ticket.
 * The server enforces the same rule; this only shows the tasks. */
async function changeStatus(status: HDTicketStatus) {
  if (props.currentStatus === status.label_agent) return;
  const current = ticketStatusStore.getStatus(props.currentStatus);
  if (status.category === "Resolved" && current?.category !== "Resolved") {
    const summary = await getTaskSummary(String(props.ticketId));
    if (summary.open) {
      openTasks.value = summary.open_tasks;
      pendingStatus.value = status.label_agent;
      showDialog.value = true;
      return;
    }
  }
  props.submitStatus(status.label_agent);
}

async function resolveAnyway(cancelTasks: boolean) {
  if (cancelTasks) {
    // one request, so a failed status save leaves the tasks open
    await callTaskApi("cancel_open_tasks_and_set_status", {
      ticket: props.ticketId,
      status: pendingStatus.value,
    });
    // don't wait on the realtime event to show our own change
    reloadTicket(String(props.ticketId));
    reloadTicketTasks(props.ticketId);
  } else {
    props.submitStatus(pendingStatus.value);
  }
  showDialog.value = false;
}

function acknowledge() {
  showDialog.value = false;
  if (props.canViewTasks) emit("viewTasks");
}

defineExpose({ changeStatus });
</script>
