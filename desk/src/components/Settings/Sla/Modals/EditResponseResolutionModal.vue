<template>
  <Dialog v-model:open="dialog" :title="__('Edit response and resolution')">
    <template #default>
      <div class="flex flex-col gap-4">
        <FormControl
          :type="'select'"
          size="sm"
          variant="subtle"
          :placeholder="__('Select Priority')"
          :label="__('Priority')"
          v-model="priorityData.priority"
          :options="priorityOptions"
          required
        />
        <div>
          <FormLabel :label="__('Response time')" required />
          <Popover bare>
            <template #trigger>
              <div
                class="mt-2 w-full bg-surface-gray-2 rounded-4 p-1.5 px-2 text-base text-ink-gray-8"
              >
                <div v-if="priorityData.response_time">
                  {{ formatTimeHMS(priorityData.response_time) }}
                </div>
                <div v-else class="text-ink-gray-4">
                  {{ __("Select time") }}
                </div>
              </div>
            </template>
            <template #default>
              <div class="absolute bg-surface-base top-2">
                <DurationPicker
                  v-model="priorityData.response_time"
                  :options="{ seconds: false }"
                />
              </div>
            </template>
          </Popover>
        </div>
        <div>
          <FormLabel :label="__('Resolution time')" required />
          <Popover bare>
            <template #trigger>
              <div
                class="mt-2 w-full bg-surface-gray-2 rounded-4 p-1.5 px-2 text-base text-ink-gray-8"
              >
                <div v-if="priorityData.resolution_time">
                  {{ formatTimeHMS(priorityData.resolution_time) }}
                </div>
                <div v-else class="text-ink-gray-4">
                  {{ __("Select time") }}
                </div>
              </div>
            </template>
            <template #default>
              <div class="absolute bg-surface-base top-2">
                <DurationPicker
                  v-model="priorityData.resolution_time"
                  :options="{ seconds: false }"
                />
              </div>
            </template>
          </Popover>
        </div>
        <Checkbox
          v-model="priorityData.default_priority"
          :label="__('Set default priority')"
        />
      </div>
    </template>
    <template #actions>
      <div class="flex justify-between">
        <div>
          <Button
            variant="subtle"
            :theme="isConfirmingDelete ? 'red' : 'gray'"
            :label="isConfirmingDelete ? __('Confirm Delete') : __('Delete')"
            @click="deleteItem"
            icon-left="lucide-trash-2"
          />
        </div>
        <div class="flex gap-2">
          <Button
            variant="subtle"
            theme="gray"
            @click="dialog = false"
            :label="__('Cancel')"
          />
          <Button variant="solid" @click="onSave" :label="__('Save')" />
        </div>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  Button,
  Checkbox,
  Dialog,
  FormControl,
  FormLabel,
  Popover,
  toast,
} from "frappe-ui";
import { inject, ref } from "vue";
import { formatTimeHMS } from "../utils";
import DurationPicker from "@/components/frappe-ui/DurationPicker.vue";
import { slaData } from "@/stores/sla";

const dialog = defineModel<boolean>();
const emit = defineEmits(["onDefaultPriorityChange"]);
const isConfirmingDelete = ref(false);

const props = defineProps({
  row: {
    type: Object,
    required: true,
  },
});

const priorityOptions = inject("priorityOptions");

const priorityData = ref({
  priority: props.row.priority,
  resolution_time: props.row.resolution_time,
  response_time: props.row.response_time,
  default_priority: props.row.default_priority,
});

const validateForm = () => {
  if (!priorityData.value.priority) {
    toast.error(__("Please select a priority"));
    return false;
  }

  const resolutionTime = parseInt(priorityData.value.resolution_time);
  if (isNaN(resolutionTime) || resolutionTime <= 0) {
    toast.error(__("Resolution time must be a positive number"));
    return false;
  }

  const responseTime = parseInt(priorityData.value.response_time);
  if (isNaN(responseTime) || responseTime <= 0) {
    toast.error(__("Response time must be a positive number"));
    return false;
  }

  if (priorityData.value.default_priority) {
    slaData.value.priorities.forEach((priority) => {
      priority.default_priority = false;
    });
  }

  return true;
};

const deleteItem = (event) => {
  event.preventDefault();
  if (!isConfirmingDelete.value) {
    isConfirmingDelete.value = true;
    return;
  }

  slaData.value.priorities.splice(
    slaData.value.priorities.indexOf(props.row),
    1
  );
};

const onSave = () => {
  if (!validateForm()) return;
  props.row.priority = priorityData.value.priority;
  props.row.resolution_time = priorityData.value.resolution_time;
  props.row.response_time = priorityData.value.response_time;
  props.row.default_priority = priorityData.value.default_priority;

  dialog.value = false;
};
</script>
