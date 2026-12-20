<template>
  <div class="rounded-5 border px-2 border-outline-gray-2 text-sm">
    <div
      class="grid gap-2 p-2 md:px-4 items-center"
      :style="{
        gridTemplateColumns: getGridTemplateColumnsForTable(columns),
      }"
      v-if="rows?.length !== 0"
    >
      <div
        v-for="column in columns"
        :key="column.key"
        class="text-ink-gray-5 whitespace-normal"
        :class="{
          'ms-2': column.key === 'workday',
        }"
      >
        {{ column.label }}
        <span v-if="column.isRequired" class="text-ink-red-6">*</span>
      </div>
    </div>
    <hr v-if="rows?.length !== 0" />
    <SlaWorkDaysListItem
      v-for="(row, index) in rows"
      :key="index + row.workday + row.id"
      :row="row"
      :rows="rows"
      :columns="columns"
      :isLast="index === rows.length - 1"
    />
    <div v-if="rows?.length === 0" class="text-center p-4 text-ink-gray-5">
      {{ __("No workdays in the list") }}
    </div>
  </div>
  <div class="flex items-center justify-between mt-2.5">
    <Button
      v-if="rows.length < 7"
      variant="subtle"
      :label="__('Add row')"
      @click="addWorkDay"
      icon-left="lucide-plus"
    />
    <ErrorMessage :message="error" />
  </div>
  <WorkDayModal v-if="addInDialog" v-model="addDialog" :workDaysList="rows" />
</template>

<script setup lang="ts">
import { Button } from "frappe-ui";
import SlaWorkDaysListItem from "./SlaWorkDaysListItem.vue";
import WorkDayModal from "./Modals/WorkDayModal.vue";
import { getGridTemplateColumnsForTable } from "@/utils";
import { __ } from "@/translation";
import { useMediaQuery } from "@vueuse/core";
import { computed, ref } from "vue";

interface WorkDay {
  workday: string;
  start_time: string;
  end_time: string;
  break_start?: string | null;
  break_end?: string | null;
  id?: string;
}

interface Column {
  key: string;
  label: string;
  isRequired?: boolean;
  width?: number | string;
}

const props = defineProps<{
  rows: WorkDay[];
  error?: string;
  // Add row opens the workday dialog instead of adding 09:00–17:00 at once.
  addInDialog?: boolean;
}>();

const addDialog = ref({ show: false, isEditing: false, data: {} });

const allDays = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

const addWorkDay = () => {
  const usedDays = new Set(props.rows.map((day) => day.workday));
  const nextDay = allDays.find((day) => !usedDays.has(day)) || allDays[0];
  const row = {
    workday: nextDay,
    start_time: "09:00:00",
    end_time: "17:00:00",
  };
  if (props.addInDialog) {
    addDialog.value = { show: true, isEditing: false, data: row };
    return;
  }
  props.rows.push({ ...row, id: Math.random().toString(36).substring(2, 9) });
};

// Below lg a Break column squeezes the day names, so rows show the break on a second line instead.
const isWide = useMediaQuery("(min-width: 1024px)");

const columns = computed<Column[]>(() => [
  {
    label: __("Day"),
    key: "workday",
    isRequired: true,
    // Room for "Wednesday" in the 640px settings panel.
    width: "minmax(6.5rem, 1fr)",
  },
  {
    label: __("Start time"),
    key: "start_time",
    isRequired: true,
  },
  {
    label: __("End time"),
    key: "end_time",
    isRequired: true,
  },
  ...(isWide.value ? [{ label: __("Break"), key: "break", width: 1.7 }] : []),
]);
</script>
