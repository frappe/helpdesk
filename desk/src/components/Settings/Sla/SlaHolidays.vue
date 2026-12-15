<template>
  <div class="flex flex-col gap-1">
    <h2 class="text-md-semibold text-ink-gray-8">
      {{ __("Work Schedule and Holidays") }}
    </h2>
    <p class="text-p-sm text-ink-gray-6 max-w-lg">
      {{
        __(
          "The clock runs when any selected working hours work. It stops on the days of the holiday list."
        )
      }}
    </p>
  </div>
  <div class="mt-5 grid grid-cols-1 gap-5 md:grid-cols-2">
    <div class="flex flex-col gap-1.5">
      <FormLabel :label="__('Working hours')" required />
      <WorkingHoursSelect
        v-model="workingHours"
        :records="workingHoursList.data || []"
        :placeholder="__('Select working hours')"
        :aria-label="__('Working hours')"
      />
      <ErrorMessage :message="slaDataErrors.working_hours" />
    </div>
    <div class="flex flex-col gap-1.5">
      <FormLabel :label="__('Holiday list')" required />
      <Popover bare align="end" :offset="8">
        <template #trigger="{ open }">
          <Button class="w-full justify-start" :label="slaData.holiday_list">
            <template #suffix>
              <span
                class="ms-auto size-4 text-ink-gray-5"
                :class="open ? 'lucide-chevron-up' : 'lucide-chevron-down'"
              />
            </template>
          </Button>
        </template>
        <template #default>
          <div
            class="min-w-40 rounded-6 bg-surface-elevation-2 shadow-2xl ring-1 ring-black ring-opacity-5 focus:outline-none"
          >
            <div class="max-h-52 overflow-y-auto p-1">
              <div
                v-for="holiday in holidayListData.data"
                :key="holiday.name"
                class="flex items-center justify-between gap-4 rounded-4 px-2 py-1.5 text-base text-ink-gray-8 cursor-pointer hover:bg-surface-gray-3"
                @click="selectHolidayList(holiday.name)"
              >
                <div class="flex items-center gap-2 w-full">
                  <input
                    name="holiday_list"
                    :checked="holiday.name === slaData.holiday_list"
                    type="radio"
                  />
                  <div class="select-none">{{ holiday.holiday_list_name }}</div>
                </div>
                <div class="flex cursor-pointer items-center gap-1">
                  <Button
                    variant="ghost"
                    @click.stop="editHolidayList(holiday)"
                    icon="lucide-edit"
                  />
                </div>
              </div>
            </div>
            <div
              class="mt-1.5 flex flex-col gap-1 border-t border-outline-elevation-2 pt-1.5 p-1"
            >
              <Button
                class="w-full !justify-start !text-ink-gray-5"
                variant="ghost"
                :label="__('Create new business holiday')"
                @click="createNewHolidayList()"
                icon-left="lucide-plus"
              />
            </div>
          </div>
        </template>
      </Popover>
      <ErrorMessage :message="slaDataErrors.holiday_list" />
    </div>
  </div>
  <ShiftTimings
    v-if="selectedRecords.length"
    class="mt-5"
    :records="selectedRecords"
    :agents="agentsOnRecord"
    @open="openWorkingHours"
  />
  <p
    v-else
    class="mt-5 rounded-6 border border-dashed border-outline-gray-2 px-3 py-10 text-center text-p-sm text-ink-gray-5"
  >
    {{ __("Select working hours to see when the clock runs.") }}
  </p>
  <Alert
    v-if="selectedRecords.length && agentHours.data"
    class="mt-3"
    :theme="clockGaps ? 'amber' : 'green'"
    :title="
      clockGaps
        ? __('No agent works in some clock hours: {0}.', [clockGaps])
        : __('Agents work in all the hours this clock runs.')
    "
    :description="
      clockGaps
        ? __('Tickets go to agents who are off shift, and the clock runs.')
        : anyTimeText
    "
  />
</template>

<script setup lang="ts">
import {
  Alert,
  Button,
  createListResource,
  ErrorMessage,
  FormLabel,
  Popover,
} from "frappe-ui";
import { computed } from "vue";
import { setActiveSettingsTab } from "../settingsModal";
import ShiftTimings from "../WorkingHours/ShiftTimings.vue";
import WorkingHoursSelect from "../WorkingHours/WorkingHoursSelect.vue";
import {
  activeWorkingHours,
  agentsByRecord,
  clockHoursWithoutAgents,
  recordsOf,
  useAgentHours,
  useWorkingHoursList,
  type AgentHours,
  type WorkingHoursRecord,
} from "../WorkingHours/workingHours";
import {
  holidayListActiveScreen,
  resetHolidayData,
} from "@/stores/holidayList";
import { slaData, slaDataErrors, validateSlaData } from "@/stores/sla";

const workingHoursList = useWorkingHoursList();

const workingHours = computed({
  get: () => slaData.value.working_hours.map((row) => row.working_hours),
  set: (names: string[]) => {
    // keep the loaded rows, so an unchanged selection leaves the form clean
    slaData.value.working_hours = names.map(
      (name) =>
        slaData.value.working_hours.find(
          (row) => row.working_hours === name
        ) || { working_hours: name }
    );
    validateSlaData("working_hours");
  },
});

const selectedRecords = computed(() =>
  workingHours.value
    .map((name) =>
      workingHoursList.data?.find(
        (record: WorkingHoursRecord) => record.name === name
      )
    )
    .filter((record): record is WorkingHoursRecord => Boolean(record))
);

const agentHours = useAgentHours();
const agentsOnRecord = computed(() => agentsByRecord(agentHours.data ?? []));

// Agents with no working hours cover every hour without a count in the legend, so the banner says so.
const anyTimeText = computed(() => {
  const count = (agentHours.data ?? []).filter(
    (agent: AgentHours) => !recordsOf(agent).length
  ).length;
  if (!count) return undefined;
  return count === 1
    ? __("1 agent has no working hours and can get tickets at any time.")
    : __("{0} agents have no working hours and can get tickets at any time.", [
        String(count),
      ]);
});

/** e.g. "Mon–Fri 00:00–08:00 · Sat 10:00–14:00"; "" when agents work in every clock hour. */
const clockGaps = computed(() => {
  if (anyTimeText.value) return "";
  const agentRecords = (workingHoursList.data ?? []).filter(
    (record: WorkingHoursRecord) => agentsOnRecord.value[record.name]
  );
  return clockHoursWithoutAgents(selectedRecords.value, agentRecords)
    .map((group) => `${group.days} ${group.text}`)
    .join(" · ");
});

const selectHolidayList = (name: string) => {
  slaData.value.holiday_list = name;
  validateSlaData("holiday_list");
};

const openWorkingHours = (name: string) =>
  setActiveSettingsTab(
    "Working Hours",
    () => (activeWorkingHours.value = name)
  );

const openHolidayList = (data: any) => {
  const previousScreen = { screen: "view", data: slaData.value.name };
  setActiveSettingsTab("Business Holidays", () => {
    holidayListActiveScreen.value = { screen: "view", data, previousScreen };
    if (!data) resetHolidayData();
  });
};
const createNewHolidayList = () => openHolidayList(null);
const editHolidayList = (data: any) => openHolidayList(data);

const holidayListData = createListResource({
  doctype: "HD Service Holiday List",
  fields: ["name", "holiday_list_name"],
  auto: true,
});
</script>

<style scoped>
input[type="radio"] {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  border: 2px solid #c5c2c2;
  border-radius: 50%;
  outline: none;
  transition: all 0.2s ease;
  background-color: white;
}

input[type="radio"]:checked {
  background-color: black;
  border: 2px solid #000;
}

input[type="radio"]:checked::after {
  content: "";
  background-color: #fff;
}

input[type="radio"]:focus {
  outline: none !important;
  box-shadow: none !important;
}
</style>
