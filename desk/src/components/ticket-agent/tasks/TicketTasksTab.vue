<template>
  <div class="flex flex-1 flex-col">
    <div
      v-if="!total && !tasks.tasks.loading"
      class="flex flex-1 flex-col items-center justify-center gap-3 p-8"
    >
      <span
        class="flex size-10 items-center justify-center rounded-lg bg-surface-gray-2 text-ink-gray-6"
      >
        <LucideListChecks class="size-5" />
      </span>
      <span class="text-lg-semibold text-ink-gray-8">{{
        __("No tasks yet")
      }}</span>
      <span class="max-w-sm text-center text-p-base text-ink-gray-6">{{
        __(
          "Break this ticket into steps for your team. Tasks stay internal and are never shown to the customer."
        )
      }}</span>
      <Button
        v-if="canEditTasks"
        class="mt-1"
        variant="solid"
        :label="__('Add the first task')"
        icon-left="lucide-plus"
        @click="openNew()"
      />
    </div>

    <template v-else>
      <div class="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3">
        <div class="flex min-w-40 flex-1 items-center gap-3">
          <Progress :value="percentDone" size="sm" class="max-w-48 flex-1" />
          <span class="text-base-medium text-ink-gray-7">{{
            __("{0} of {1} done", [done, total])
          }}</span>
        </div>
        <Checkbox
          v-model="showCompleted"
          size="sm"
          :label="__('Show completed')"
        />
        <Button
          v-if="canEditTasks"
          variant="solid"
          :label="__('New task')"
          icon-left="lucide-plus"
          @click="openNew()"
        />
      </div>

      <div
        v-if="!canEditTasks"
        class="mx-5 mb-3 flex items-center gap-2 rounded-lg bg-surface-gray-2 p-3 text-p-sm text-ink-gray-7"
      >
        <LucideLock class="size-4 shrink-0 text-ink-gray-6" />
        {{ __("This ticket is resolved. Reopen it to change its tasks.") }}
      </div>

      <div class="px-3 pb-4">
        <Tree
          v-model:expanded="expanded"
          :nodes="visibleTasks"
          node-key="name"
          guides="lines"
          :draggable="canEditTasks"
          @drag-end="onDragEnd"
        >
          <template #item-prefix="{ node }">
            <span class="flex items-center gap-2">
              <Checkbox
                size="sm"
                :model-value="isTaskClosed(asTask(node))"
                :disabled="!canEditTasks"
                :aria-label="
                  isTaskClosed(asTask(node))
                    ? __('Mark as not done')
                    : __('Mark as done')
                "
                @click.stop
                @update:model-value="toggleDone(asTask(node))"
              />
              <Dropdown v-if="canEditTasks" :options="statusMenu(asTask(node))">
                <button
                  type="button"
                  class="flex size-6 items-center justify-center rounded hover:bg-surface-gray-3"
                  :aria-label="__('Change status')"
                  :title="__(asTask(node).status)"
                  @click.stop
                >
                  <TaskStatusIcon :status="asTask(node).status" />
                </button>
              </Dropdown>
              <span
                v-else
                class="flex size-6 items-center justify-center"
                :title="__(asTask(node).status)"
              >
                <TaskStatusIcon :status="asTask(node).status" />
              </span>
            </span>
          </template>

          <template #item-label="{ node }">
            <span class="flex min-w-0 items-center gap-2">
              <Tooltip
                :text="asTask(node).title"
                :disabled="!truncatedTitles.has(String(node.name))"
              >
                <button
                  type="button"
                  class="truncate text-left text-base"
                  :class="
                    isTaskClosed(asTask(node))
                      ? 'text-ink-gray-5 line-through'
                      : asTask(node).depth === 0
                      ? 'font-medium text-ink-gray-8'
                      : 'text-ink-gray-8'
                  "
                  @mouseenter="checkTruncated($event, asTask(node))"
                  @click.stop="openEdit(asTask(node))"
                >
                  {{ asTask(node).title }}
                </button>
              </Tooltip>
              <Badge
                v-if="asTask(node).descendants"
                :label="`${
                  asTask(node).descendants - asTask(node).open_descendants
                }/${asTask(node).descendants}`"
                size="sm"
              />
            </span>
          </template>

          <template #item-suffix="{ node }">
            <span class="flex items-center gap-3" @click.stop>
              <span
                class="hidden w-20 items-center gap-1 text-sm text-ink-gray-6 sm:flex"
              >
                <component
                  :is="priorityIcon(asTask(node).priority)"
                  class="size-3.5"
                />
                {{ __(asTask(node).priority) }}
              </span>
              <span class="hidden w-36 sm:block">
                <Badge
                  v-if="isTaskOverdue(asTask(node))"
                  theme="gray"
                  variant="outline"
                  size="sm"
                  :label="__('Overdue · {0}', [formatDue(asTask(node))])"
                />
                <span
                  v-else-if="asTask(node).due_date"
                  class="flex items-center gap-1 text-sm text-ink-gray-6"
                >
                  <LucideCalendar class="size-3.5" />
                  {{ formatDue(asTask(node)) }}
                </span>
              </span>
              <Tooltip
                v-if="asTask(node).assigned_to"
                :text="userStore.getUser(asTask(node).assigned_to).full_name"
              >
                <Avatar
                  size="sm"
                  :label="userStore.getUser(asTask(node).assigned_to).full_name"
                  :image="
                    userStore.getUser(asTask(node).assigned_to).user_image
                  "
                />
              </Tooltip>
              <span v-else class="w-5" />
              <Dropdown
                v-if="canEditTasks"
                :options="actionsMenu(asTask(node))"
                align="end"
              >
                <Button
                  variant="ghost"
                  size="sm"
                  icon="lucide-ellipsis"
                  :aria-label="__('More actions')"
                />
              </Dropdown>
            </span>
          </template>
        </Tree>
        <Button
          v-if="canEditTasks"
          class="mt-1"
          variant="ghost"
          :label="__('Add task')"
          icon-left="lucide-plus"
          @click="openNew()"
        />
      </div>
    </template>

    <TaskModal
      v-model="showModal"
      :ticket-id="ticketId"
      :ticket-subject="ticket.doc?.subject || ''"
      :task="editingTask"
      :default-parent="defaultParent"
      :tasks="tasks.tasks.data || []"
      :read-only="!canEditTasks"
      @saved="tasks.reload()"
      @complete-with-subtasks="askCompleteAll"
    />
    <OpenTasksDialog
      v-model="showCompleteAll"
      :title="__('Complete {0} open subtasks too?', [completeAllItems.length])"
      :message="
        __('“{0}” can be done only when its subtasks are closed.', [
          completeAllTarget?.title,
        ])
      "
      :tasks="completeAllItems"
      :base-depth="(completeAllTarget?.depth || 0) + 1"
      icon="lucide-circle-check"
      :confirm-label="__('Complete all')"
      :on-confirm="completeAll"
    />
  </div>
</template>

<script setup lang="ts">
import {
  callTaskApi,
  flattenTasks,
  isTaskClosed,
  isTaskOverdue,
  TASK_STATUSES,
  TaskPriority,
  TaskStatus,
  TicketTask,
  TicketTasksSymbol,
} from "@/composables/useTicketTasks";
import { globalStore } from "@/stores/globalStore";
import { useTicketStatusStore } from "@/stores/ticketStatus";
import { useUserStore } from "@/stores/user";
import { __ } from "@/translation";
import { TicketSymbol } from "@/types";
import {
  Avatar,
  Badge,
  Button,
  Checkbox,
  Dropdown,
  Progress,
  toast,
  Tooltip,
  Tree,
  type DropInfo,
  type TreeNode,
} from "frappe-ui";
import { computed, h, inject, reactive, ref, watch } from "vue";
import LucideCalendar from "~icons/lucide/calendar";
import LucideListChecks from "~icons/lucide/list-checks";
import LucideLock from "~icons/lucide/lock";
import LucideSignal from "~icons/lucide/signal";
import LucideSignalHigh from "~icons/lucide/signal-high";
import LucideSignalLow from "~icons/lucide/signal-low";
import LucideSignalMedium from "~icons/lucide/signal-medium";
import OpenTasksDialog from "./OpenTasksDialog.vue";
import TaskModal from "./TaskModal.vue";
import TaskStatusIcon from "./TaskStatusIcon.vue";

const ticket = inject(TicketSymbol)!;
const tasks = inject(TicketTasksSymbol)!;
const userStore = useUserStore();
const ticketStatusStore = useTicketStatusStore();
const { $dialog } = globalStore();

const ticketId = computed(() => String(ticket.value.doc?.name));
// a resolved ticket's tasks are read-only, as the server enforces
const canEditTasks = computed(
  () =>
    ticketStatusStore.getStatus(ticket.value.doc?.status)?.category !==
    "Resolved"
);
const total = computed(() => tasks.total.value);
const done = computed(() => tasks.done.value);
const percentDone = computed(() =>
  total.value ? Math.round((done.value / total.value) * 100) : 0
);
const showCompleted = ref(true);

const asTask = (node: TreeNode) => node as unknown as TicketTask;

// titles cut off at their current width, so only those get a tooltip
const truncatedTitles = reactive(new Set<string>());
function checkTruncated(event: MouseEvent, task: TicketTask) {
  const el = event.currentTarget as HTMLElement;
  if (el.scrollWidth > el.clientWidth) truncatedTitles.add(String(task.name));
  else truncatedTitles.delete(String(task.name));
}

// a closed task stays visible while it still has open subtasks
function filterVisible(list: TicketTask[]): TicketTask[] {
  return list
    .filter((t) => !isTaskClosed(t) || t.open_descendants > 0)
    .map((t) => ({ ...t, children: filterVisible(t.children || []) }));
}
const visibleTasks = computed<TreeNode[]>(() => {
  const all = (tasks.tasks.data || []) as TicketTask[];
  return (showCompleted.value ? all : filterVisible(all)) as TreeNode[];
});

// parents open by default; a parent the agent collapsed stays collapsed
const expanded = ref<(string | number)[]>([]);
const seenParents = new Set<string>();
watch(
  () => tasks.all.value,
  (all) => {
    const fresh = all
      .filter((t) => t.children?.length && !seenParents.has(String(t.name)))
      .map((t) => t.name);
    fresh.forEach((name) => seenParents.add(String(name)));
    if (fresh.length) expanded.value = [...expanded.value, ...fresh];
  },
  { immediate: true }
);

const priorityIcons = {
  Urgent: LucideSignal,
  High: LucideSignalHigh,
  Medium: LucideSignalMedium,
  Low: LucideSignalLow,
};
const priorityIcon = (p: TaskPriority) => priorityIcons[p] || LucideSignalLow;

function formatDue(task: TicketTask) {
  if (!task.due_date) return "";
  const date = new Date(task.due_date.replace(" ", "T"));
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

const showModal = ref(false);
const editingTask = ref<TicketTask | null>(null);
const defaultParent = ref<string | null>(null);

function openNew(parent: TicketTask | null = null) {
  editingTask.value = null;
  defaultParent.value = parent ? String(parent.name) : null;
  if (parent) expanded.value = [...expanded.value, parent.name];
  showModal.value = true;
}

function openEdit(task: TicketTask) {
  editingTask.value = task;
  defaultParent.value = null;
  showModal.value = true;
}

const showCompleteAll = ref(false);
const completeAllTarget = ref<TicketTask | null>(null);
const completeAllItems = computed(() =>
  flattenTasks(completeAllTarget.value?.children || []).filter(
    (t) => !isTaskClosed(t)
  )
);

function askCompleteAll(task: TicketTask) {
  completeAllTarget.value = task;
  showCompleteAll.value = true;
}

async function completeAll() {
  if (!completeAllTarget.value) return;
  await callTaskApi("complete_task", {
    name: completeAllTarget.value.name,
    include_subtasks: 1,
  });
  showCompleteAll.value = false;
  tasks.reload();
}

async function setStatus(task: TicketTask, status: TaskStatus) {
  if (task.status === status) return;
  if (status === "Done" && task.open_descendants > 0) {
    askCompleteAll(task);
    return;
  }
  await callTaskApi("update_task", { name: task.name, fields: { status } });
  tasks.reload();
}

function toggleDone(task: TicketTask) {
  setStatus(task, isTaskClosed(task) ? "Open" : "Done");
}

function statusMenu(task: TicketTask) {
  return TASK_STATUSES.map((status) => ({
    label: __(status),
    icon: () => h(TaskStatusIcon, { status }),
    onClick: () => setStatus(task, status),
  }));
}

function actionsMenu(task: TicketTask) {
  const options = [
    {
      label: __("Add subtask"),
      icon: "lucide-plus",
      onClick: () => openNew(task),
    },
    {
      label: __("Edit"),
      icon: "lucide-pencil",
      onClick: () => openEdit(task),
    },
  ];
  return [
    { group: __("Actions"), hideLabel: true, options },
    {
      group: __("Danger"),
      hideLabel: true,
      options: [
        {
          label: task.descendants
            ? __("Delete with {0} subtasks", [task.descendants])
            : __("Delete"),
          icon: "lucide-trash-2",
          theme: "red",
          onClick: () => confirmDelete(task),
        },
      ],
    },
  ];
}

function confirmDelete(task: TicketTask) {
  $dialog({
    title: __("Delete task"),
    message: task.descendants
      ? __("Delete “{0}” and its {1} subtasks? This cannot be undone.", [
          task.title,
          task.descendants,
        ])
      : __("Delete “{0}”? This cannot be undone.", [task.title]),
    actions: [
      {
        label: __("Delete"),
        theme: "red",
        variant: "solid",
        onClick: async ({ close }) => {
          const res = await callTaskApi("delete_task", { name: task.name });
          close();
          toast.success(
            res.deleted > 1
              ? __("Deleted {0} tasks", [res.deleted])
              : __("Task deleted")
          );
          tasks.reload();
        },
      },
    ],
  });
}

function childrenOf(parent: string | null, list: TicketTask[]) {
  if (!parent) return list;
  return (
    flattenTasks(list).find((t) => String(t.name) === parent)?.children || []
  );
}

async function onDragEnd(info: DropInfo | null) {
  if (!info) return;
  const moved = asTask(info.node);
  const parent = info.to === null ? null : String(info.to);
  const others = (list: TicketTask[]) =>
    childrenOf(parent, list).filter((t) => t.name !== moved.name);
  // hidden (completed) siblings shift the index: place after the visible one before it
  const visible = others(visibleTasks.value as unknown as TicketTask[]);
  const full = others(tasks.tasks.data || []);
  const before = visible[info.newIndex - 1];
  const index = before ? full.findIndex((t) => t.name === before.name) + 1 : 0;
  if (parent) expanded.value = [...expanded.value, info.to!];
  await callTaskApi("move_task", {
    name: moved.name,
    new_parent: parent,
    index,
  });
  tasks.reload();
}
</script>
