<template>
  <div class="flex flex-col gap-1">
    <h2 class="text-md-semibold text-ink-gray-8">
      {{ __("Work Schedule") }}
    </h2>
    <p class="text-p-sm text-ink-gray-6 max-w-lg">
      {{
        __(
          "The clock runs when any selected working hours work. Each one's holiday list stops it on its holidays."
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
  </div>
  <ShiftTimings
    v-if="selectedRecords.length"
    class="mt-5"
    :records="selectedRecords"
    :agent-counts="agentCounts.data ?? {}"
    @open="openWorkingHours"
  />
  <p
    v-else
    class="mt-5 rounded-6 border border-dashed border-outline-gray-2 px-3 py-10 text-center text-p-sm text-ink-gray-5"
  >
    {{ __("Select working hours to see when the clock runs.") }}
  </p>
</template>

<script setup lang="ts">
import { ErrorMessage, FormLabel } from "frappe-ui";
import { computed } from "vue";
import { setActiveSettingsTab } from "../settingsModal";
import ShiftTimings from "../WorkingHours/ShiftTimings.vue";
import WorkingHoursSelect from "../WorkingHours/WorkingHoursSelect.vue";
import {
  activeWorkingHours,
  useAgentCounts,
  useWorkingHoursList,
  type WorkingHoursRecord,
} from "../WorkingHours/workingHours";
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

const agentCounts = useAgentCounts();

const openWorkingHours = (name: string) =>
  setActiveSettingsTab(
    "Working Hours",
    () => (activeWorkingHours.value = name)
  );
</script>
