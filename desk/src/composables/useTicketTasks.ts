import { reloadTicketFeed } from "@/composables/useTicket";
import { globalStore } from "@/stores/globalStore";
import { call, createResource, toast } from "frappe-ui";
import {
  computed,
  InjectionKey,
  onBeforeUnmount,
  onMounted,
  Ref,
  watch,
} from "vue";

export type TaskStatus = "Open" | "In Progress" | "Done" | "Canceled";
export type TaskPriority = "Low" | "Medium" | "High" | "Urgent";

export interface TicketTask {
  name: number | string;
  title: string;
  description?: string;
  status: TaskStatus;
  priority: TaskPriority;
  assigned_to?: string | null;
  due_date?: string | null;
  parent_task?: string | null;
  position: number;
  depth: number;
  children: TicketTask[];
  descendants: number;
  open_descendants: number;
}

export interface OpenTask {
  name: number | string;
  title: string;
  status: TaskStatus;
  assigned_to?: string | null;
  due_date?: string | null;
  depth: number;
}

export interface TaskSummary {
  total: number;
  done: number;
  open: number;
  open_tasks: OpenTask[];
}

export const TASK_STATUSES: TaskStatus[] = [
  "Open",
  "In Progress",
  "Done",
  "Canceled",
];
export const TASK_PRIORITIES: TaskPriority[] = [
  "Low",
  "Medium",
  "High",
  "Urgent",
];
// depth of the deepest task: three levels in all, as the server enforces
export const MAX_TASK_DEPTH = 2;
const TASKS_UPDATE_EVENT = "helpdesk:ticket-tasks-update";

export function isTaskClosed(task: { status: TaskStatus }) {
  return task.status === "Done" || task.status === "Canceled";
}

export function isTaskOverdue(task: {
  status: TaskStatus;
  due_date?: string | null;
}) {
  return (
    !!task.due_date &&
    !isTaskClosed(task) &&
    new Date(task.due_date.replace(" ", "T")) < new Date()
  );
}

/** Levels below a task: 0 for a leaf. */
export function taskHeight(task: TicketTask): number {
  if (!task.children?.length) return 0;
  return 1 + Math.max(...task.children.map(taskHeight));
}

export function flattenTasks(tasks: TicketTask[]): TicketTask[] {
  return tasks.flatMap((t) => [t, ...flattenTasks(t.children || [])]);
}

export function taskErrorMessage(error: any): string {
  return error?.messages?.[0] || error?.message || String(error);
}

/** Calls a `helpdesk.api.task` endpoint, toasting the server's message on failure. */
export async function callTaskApi<T = any>(
  method: string,
  params: Record<string, unknown>
): Promise<T> {
  try {
    return await call(`helpdesk.api.task.${method}`, params);
  } catch (error) {
    toast.error(taskErrorMessage(error));
    throw error;
  }
}

const taskReloaders = new Set<(data: { ticket_id: string }) => void>();

/** Reloads the ticket's open task lists, for changes made outside them. */
export function reloadTicketTasks(ticketId: string | number) {
  taskReloaders.forEach((reload) => reload({ ticket_id: String(ticketId) }));
}

export function getTaskSummary(ticket: string): Promise<TaskSummary> {
  return callTaskApi<TaskSummary>("get_task_summary", { ticket });
}

/** The ticket's task tree, kept fresh through the ticket's realtime room. */
export function useTicketTasks(ticketId: Ref<string>) {
  const { $socket } = globalStore();

  const tasks = createResource({
    url: "helpdesk.api.task.get_tasks",
    makeParams: () => ({ ticket: ticketId.value }),
    initialData: [],
  });

  watch(
    ticketId,
    (id) => {
      if (id) tasks.reload();
    },
    { immediate: true }
  );

  const all = computed(() => flattenTasks(tasks.data || []));
  const total = computed(() => all.value.length);
  const done = computed(() => all.value.filter(isTaskClosed).length);
  const open = computed(() => total.value - done.value);

  function reload() {
    tasks.reload();
    reloadTicketFeed(ticketId.value);
  }

  function onTasksUpdate(data: { ticket_id: string }) {
    if (String(data.ticket_id) === String(ticketId.value)) reload();
  }

  onMounted(() => {
    $socket.on(TASKS_UPDATE_EVENT, onTasksUpdate);
    taskReloaders.add(onTasksUpdate);
  });
  onBeforeUnmount(() => {
    $socket.off(TASKS_UPDATE_EVENT, onTasksUpdate);
    taskReloaders.delete(onTasksUpdate);
  });

  return { tasks, all, total, done, open, reload };
}

export type TicketTasks = ReturnType<typeof useTicketTasks>;
export const TicketTasksSymbol: InjectionKey<TicketTasks> =
  Symbol("ticketTasks");
