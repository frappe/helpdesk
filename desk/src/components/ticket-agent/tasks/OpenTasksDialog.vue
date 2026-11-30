<template>
  <Dialog v-model:open="open" :title="title" :icon="icon" size="lg">
    <template #default>
      <div class="flex flex-col gap-4">
        <p class="text-p-base text-ink-gray-7">{{ message }}</p>
        <ul
          class="flex max-h-60 flex-col overflow-y-auto rounded-lg bg-surface-gray-1 p-1"
        >
          <li
            v-for="task in tasks"
            :key="task.name"
            class="flex h-8 shrink-0 items-center gap-2 px-2 text-base text-ink-gray-8"
            :style="{ paddingInlineStart: `${8 + indentOf(task) * 22}px` }"
          >
            <TaskStatusIcon :status="task.status" />
            <span class="flex-1 truncate">{{ task.title }}</span>
            <Badge
              v-if="isTaskOverdue(task)"
              :label="__('Overdue')"
              theme="gray"
              variant="outline"
              size="sm"
            />
            <Avatar
              v-if="task.assigned_to"
              size="sm"
              :label="userStore.getUser(task.assigned_to).full_name"
              :image="userStore.getUser(task.assigned_to).user_image"
            />
          </li>
        </ul>
        <Checkbox
          v-if="checkboxLabel"
          v-model="checked"
          size="sm"
          :label="checkboxLabel"
        />
        <p v-if="hint" class="text-p-sm text-ink-gray-5">{{ hint }}</p>
      </div>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button
          v-if="!hideCancel"
          :label="__('Cancel')"
          @click="open = false"
        />
        <Button
          variant="solid"
          :label="confirmLabel"
          :loading="loading"
          @click="confirm"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { isTaskOverdue, OpenTask } from "@/composables/useTicketTasks";
import { useUserStore } from "@/stores/user";
import { __ } from "@/translation";
import { Avatar, Badge, Button, Checkbox, Dialog } from "frappe-ui";
import { Component, ref, watch } from "vue";
import TaskStatusIcon from "./TaskStatusIcon.vue";

const props = defineProps<{
  title: string;
  message: string;
  tasks: OpenTask[];
  confirmLabel: string;
  icon?: string | Component;
  /** No Cancel button: the primary button only closes. */
  hideCancel?: boolean;
  checkboxLabel?: string;
  hint?: string;
  /** Depth of the shallowest listed task, so subtasks indent under it. */
  baseDepth?: number;
  /** Runs on the primary button; the dialog shows it loading until it settles. */
  onConfirm: (checked: boolean) => Promise<void> | void;
}>();

const open = defineModel<boolean>({ default: false });
const userStore = useUserStore();
const checked = ref(false);
const loading = ref(false);

watch(open, (value) => {
  if (value) checked.value = false;
});

function indentOf(task: OpenTask) {
  return props.baseDepth === undefined ? 0 : task.depth - props.baseDepth;
}

async function confirm() {
  loading.value = true;
  try {
    await props.onConfirm(checked.value);
  } finally {
    loading.value = false;
  }
}
</script>
