<template>
  <Dialog
    v-model:open="open"
    :title="readOnly ? __('Task') : task ? __('Edit task') : __('New task')"
    :message="__('On #{0} {1}', [ticketId, ticketSubject])"
    size="xl"
  >
    <template #default>
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <FormControl
          ref="titleInput"
          v-model="draft.title"
          :label="__('Title')"
          :placeholder="__('What needs to be done?')"
          :required="true"
          :disabled="readOnly"
          maxlength="140"
        />
        <Textarea
          v-model="draft.description"
          :label="__('Description')"
          :placeholder="__('Add details for the assignee')"
          :rows="3"
          :disabled="readOnly"
        />
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Select
            v-model="draft.status"
            :label="__('Status')"
            :options="statusOptions"
            :disabled="readOnly"
          />
          <Combobox
            v-model="draft.assigned_to"
            :label="__('Assigned to')"
            :options="agentOptions"
            :placeholder="__('Search agents')"
            :disabled="readOnly"
            open-on-focus
          />
          <DateTimePicker
            v-model="draft.due_date"
            :label="__('Due date')"
            :placeholder="__('Select date and time')"
            :disabled="readOnly"
          />
          <Select
            v-model="draft.priority"
            :label="__('Priority')"
            :options="priorityOptions"
            :disabled="readOnly"
          />
        </div>
        <div class="flex flex-col gap-1.5">
          <Combobox
            v-model="draft.parent_task"
            :label="__('Parent task')"
            :options="parentOptions"
            :placeholder="__('Search tasks on this ticket')"
            :disabled="readOnly"
            open-on-focus
          />
          <span class="text-p-sm text-ink-gray-5">{{ parentHint }}</span>
        </div>
      </form>
      <div
        v-if="confirmingDelete"
        class="mt-4 flex items-center gap-2 rounded-lg bg-surface-gray-2 p-3"
      >
        <LucideTriangleAlert class="size-4 shrink-0 text-ink-gray-6" />
        <span class="flex-1 text-p-sm text-ink-gray-7">{{
          deleteMessage
        }}</span>
        <Button :label="__('Keep')" @click="confirmingDelete = false" />
        <Button
          theme="red"
          variant="solid"
          :label="__('Delete')"
          :loading="deleting"
          @click="deleteTask"
        />
      </div>
    </template>
    <template #actions>
      <div class="flex items-center gap-2">
        <Button
          v-if="task && !readOnly"
          variant="ghost"
          theme="red"
          :label="__('Delete')"
          icon-left="lucide-trash-2"
          @click="confirmingDelete = true"
        />
        <div class="flex-1" />
        <Button
          :label="readOnly ? __('Close') : __('Cancel')"
          @click="open = false"
        />
        <Button
          v-if="!readOnly"
          variant="solid"
          :label="task ? __('Update') : __('Create')"
          :disabled="!draft.title.trim()"
          :loading="saving"
          @click="submit"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import {
  callTaskApi,
  isTaskClosed,
  MAX_TASK_DEPTH,
  TASK_PRIORITIES,
  TASK_STATUSES,
  taskHeight,
  TaskPriority,
  TaskStatus,
  TicketTask,
  flattenTasks,
} from "@/composables/useTicketTasks";
import { useAgentStore } from "@/stores/agent";
import { __ } from "@/translation";
import {
  Button,
  Combobox,
  DateTimePicker,
  Dialog,
  FormControl,
  Select,
  Textarea,
  toast,
} from "frappe-ui";
import { computed, nextTick, reactive, ref, watch } from "vue";
import LucideTriangleAlert from "~icons/lucide/triangle-alert";

const props = defineProps<{
  ticketId: string;
  ticketSubject: string;
  /** The task being edited; empty for a new one. */
  task?: TicketTask | null;
  /** Parent preselected for a new task ("Add subtask"). */
  defaultParent?: string | null;
  tasks: TicketTask[];
  /** Shows the task without letting it be changed, as on a resolved ticket. */
  readOnly?: boolean;
}>();

const emit = defineEmits<{
  saved: [];
  /** Edited to Done while subtasks are open; the tab asks to complete them. */
  completeWithSubtasks: [task: TicketTask];
}>();

const open = defineModel<boolean>({ default: false });
const agentStore = useAgentStore();
const titleInput = ref();
const saving = ref(false);
const deleting = ref(false);
const confirmingDelete = ref(false);

const NO_PARENT = "";
const draft = reactive({
  title: "",
  description: "",
  status: "Open" as TaskStatus,
  priority: "Medium" as TaskPriority,
  assigned_to: null as string | null,
  due_date: "",
  parent_task: NO_PARENT as string,
});

watch(open, async (value) => {
  if (!value) return;
  const task = props.task;
  Object.assign(draft, {
    title: task?.title || "",
    description: task?.description || "",
    status: task?.status || "Open",
    priority: task?.priority || "Medium",
    assigned_to: task?.assigned_to || null,
    due_date: task?.due_date || "",
    parent_task: String(task?.parent_task || props.defaultParent || NO_PARENT),
  });
  confirmingDelete.value = false;
  if (!agentStore.agents.data?.length) agentStore.agents.fetch();
  await nextTick();
  titleInput.value?.$el?.querySelector("input")?.focus();
});

const statusOptions = TASK_STATUSES.map((s) => ({ label: __(s), value: s }));
const priorityOptions = TASK_PRIORITIES.map((p) => ({
  label: __(p),
  value: p,
}));

const agentOptions = computed(() =>
  (agentStore.agents.data || []).map((a) => ({
    label: a.agent_name || a.user,
    value: a.user,
    description: a.user,
  }))
);

// the task and its subtasks: never valid parents for the task itself
const ownSubtree = computed(() => {
  if (!props.task) return new Set<string>();
  return new Set(
    [props.task, ...flattenTasks(props.task.children || [])].map((t) =>
      String(t.name)
    )
  );
});

const parentOptions = computed(() => {
  const height = props.task ? taskHeight(props.task) : 0;
  const byName = new Map(
    flattenTasks(props.tasks).map((t) => [String(t.name), t])
  );
  const eligible = flattenTasks(props.tasks).filter(
    (t) =>
      !ownSubtree.value.has(String(t.name)) &&
      t.depth + 1 + height <= MAX_TASK_DEPTH
  );
  return [
    {
      label: __("None (top-level task)"),
      value: NO_PARENT,
      description: __("Adds the task at the top level"),
    },
    ...eligible.map((t) => ({
      label: t.title,
      value: String(t.name),
      description: t.parent_task
        ? __("Subtask of {0}", [byName.get(String(t.parent_task))?.title])
        : __("Top-level task"),
    })),
  ];
});

const parentHint = computed(() =>
  props.task?.children?.length
    ? __(
        "This task has subtasks, so it can only sit where they still fit three levels deep."
      )
    : __("Only tasks on this ticket, up to two levels deep, are listed.")
);

const deleteMessage = computed(() => {
  const count = props.task?.descendants || 0;
  return count
    ? __("Delete this task and its {0} subtasks? This cannot be undone.", [
        count,
      ])
    : __("Delete this task? This cannot be undone.");
});

function fields() {
  return {
    title: draft.title.trim(),
    description: draft.description,
    status: draft.status,
    priority: draft.priority,
    assigned_to: draft.assigned_to || null,
    due_date: draft.due_date || null,
    parent_task: draft.parent_task || null,
  };
}

async function submit() {
  if (!draft.title.trim() || saving.value) return;
  saving.value = true;
  try {
    const values = fields();
    const task = props.task;
    // Done with open subtasks goes through the "Complete all" dialog instead
    const needsCompleteAll =
      task &&
      values.status === "Done" &&
      !isTaskClosed(task) &&
      task.open_descendants > 0;
    if (needsCompleteAll) values.status = task.status;

    if (task) {
      await callTaskApi("update_task", { name: task.name, fields: values });
    } else {
      await callTaskApi("create_task", {
        ticket: props.ticketId,
        fields: values,
      });
      toast.success(__("Task created"));
    }
    open.value = false;
    emit("saved");
    if (needsCompleteAll) emit("completeWithSubtasks", task);
  } finally {
    saving.value = false;
  }
}

async function deleteTask() {
  if (!props.task) return;
  deleting.value = true;
  try {
    await callTaskApi("delete_task", { name: props.task.name });
    open.value = false;
    emit("saved");
  } finally {
    deleting.value = false;
  }
}
</script>
