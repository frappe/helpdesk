<template>
  <SettingsLayoutBase
    :title="__('Working Hours')"
    :description="
      agents
        ? __(
            'Set the hours when agents work. SLA policies and auto-assignment use them.'
          )
        : __('Set the hours when your team works. SLA policies use them.')
    "
  >
    <template #header-actions>
      <Button
        :label="__('New')"
        theme="gray"
        variant="solid"
        icon-left="lucide-plus"
        class="rtl:flex-row-reverse"
        @click="activeWorkingHours = ''"
      />
    </template>
    <!-- Coverage shows agents on shift, so it goes with the agents -->
    <template v-if="agents" #header-bottom>
      <TabButtons v-model="tab" :options="tabs" class="w-fit" />
    </template>
    <template #content>
      <div
        v-if="records.list.loading && !records.data"
        class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <p
        v-else-if="!records.data?.length"
        class="rounded-6 border border-dashed border-outline-gray-2 px-3 py-10 text-center text-p-sm text-ink-gray-5"
      >
        {{ __("No working hours yet. Click New to add the first one.") }}
      </p>
      <div v-else-if="tab === 'list' || !agents" class="-mx-2">
        <div
          class="hidden gap-4 px-2 text-sm text-ink-gray-5 md:grid"
          :class="columns"
        >
          <span>{{ __("Name") }}</span>
          <span>{{ __("Hours") }}</span>
          <span v-if="agents">{{ __("Agents") }}</span>
          <span />
        </div>
        <hr class="mx-2 mt-2 hidden md:block" />
        <ul>
          <li v-for="(record, index) in records.data" :key="record.name">
            <!-- the name button's overlay opens the record; the avatars and "..." sit above it (z-10) -->
            <div
              class="relative grid min-h-14 w-full items-center gap-1 rounded-4 py-3 pe-10 ps-2 hover:bg-surface-sidebar md:gap-4 md:pe-2"
              :class="columns"
            >
              <span
                class="flex min-w-0 items-center gap-2 text-base-medium text-ink-gray-8"
              >
                <span
                  class="size-2.5 shrink-0 rounded-full"
                  :class="dotClass(record.color)"
                />
                <button
                  type="button"
                  class="min-w-0 break-words text-start outline-none after:absolute after:inset-0 after:rounded-4 focus-visible:after:ring-2 focus-visible:after:ring-outline-gray-3"
                  @click="activeWorkingHours = record.name"
                >
                  {{ record.name }}
                </button>
                <Badge
                  v-if="isWorkingAt(record, now)"
                  theme="green"
                  :label="__('Active now')"
                  class="shrink-0"
                />
              </span>
              <span class="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-1">
                <!-- the days and times are for the eye; screen readers get the summary below -->
                <span class="flex shrink-0 gap-0.5" aria-hidden="true">
                  <span
                    v-for="day in WEEKDAYS"
                    :key="day"
                    class="flex size-5 items-center justify-center rounded-2 text-xs"
                    :class="
                      record.hours.some((row) => row.workday === day)
                        ? 'bg-surface-gray-3 text-ink-gray-8'
                        : 'text-ink-gray-4'
                    "
                  >
                    {{ __(day).charAt(0) }}
                  </span>
                </span>
                <span class="min-w-0 text-sm" aria-hidden="true">
                  <span class="block text-ink-gray-8">
                    {{ hoursText[record.name].usual }}
                  </span>
                  <span
                    v-if="hoursText[record.name].notes.length"
                    class="block text-ink-gray-5"
                  >
                    {{ hoursText[record.name].notes.join(" · ") }}
                  </span>
                </span>
                <span class="sr-only">
                  {{ summarizeHours(record.hours).join(" · ") }}
                </span>
              </span>
              <!-- z-10 lifts the avatars over the name's overlay, so their tooltips show -->
              <template v-if="agents">
                <span
                  v-if="byRecord[record.name]?.length"
                  class="relative z-10 flex w-fit min-w-0"
                >
                  <MultipleAvatar
                    :avatars="avatarsOf(record.name)"
                    :max="2"
                    hide-name
                  />
                  <!-- the "+n" names live in a hover tooltip; screen readers get them here -->
                  <span class="sr-only">
                    {{
                      avatarsOf(record.name)
                        .slice(2)
                        .map((agent) => agent.label)
                        .join(", ")
                    }}
                  </span>
                </span>
                <span v-else class="text-sm text-ink-gray-5">
                  {{ __("No agents") }}
                </span>
              </template>
              <!-- below md the columns stack, so the menu pins to the row's top end -->
              <Dropdown align="end" :options="rowActions(record)">
                <Button
                  icon="lucide-more-horizontal"
                  variant="ghost"
                  :label="__('Options')"
                  class="absolute end-2 top-3 z-10 md:relative md:end-auto md:top-auto"
                />
              </Dropdown>
            </div>
            <hr v-if="index < records.data.length - 1" class="mx-2" />
          </li>
        </ul>
      </div>
      <div v-else class="flex flex-col gap-4">
        <ShiftTimings
          :records="records.data"
          :agents="byRecord"
          @open="activeWorkingHours = $event"
        />
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import {
  Badge,
  Button,
  Dropdown,
  LoadingIndicator,
  TabButtons,
  toast,
} from "frappe-ui";
import { computed } from "vue";
import MultipleAvatar from "@/components/MultipleAvatar.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import ShiftTimings from "./ShiftTimings.vue";
import {
  activeWorkingHours,
  agentsByRecord,
  deleteWorkingHours,
  describeHours,
  dotClass,
  duplicateWorkingHours,
  isWorkingAt,
  summarizeHours,
  useAgentHours,
  useWeekNow,
  WEEKDAYS,
  type WorkingHoursRecord,
  whileAgentShifts,
} from "./workingHours";

const props = defineProps<{ records: any }>();
const tab = defineModel<string>("tab", { default: "list" });

const tabs = [
  { label: __("List"), value: "list" },
  { label: __("Coverage"), value: "coverage" },
];

const agents = whileAgentShifts(useAgentHours);
const now = useWeekNow();

const hoursText = computed(() =>
  Object.fromEntries(
    (props.records.data ?? []).map((record: WorkingHoursRecord) => [
      record.name,
      describeHours(record.hours),
    ])
  )
);

// The last column is the row's "..." menu button.
const columns = computed(() =>
  agents.value
    ? "md:grid-cols-[minmax(9rem,3fr)_minmax(0,6fr)_minmax(6rem,2fr)_1.75rem]"
    : "md:grid-cols-[minmax(9rem,3fr)_minmax(0,7fr)_1.75rem]"
);

function rowActions(record: WorkingHoursRecord) {
  return [
    {
      label: __("Duplicate"),
      icon: "lucide-copy",
      onClick: () => duplicate(record),
    },
    {
      label: __("Delete"),
      icon: "lucide-trash-2",
      theme: "red" as const,
      onClick: () =>
        deleteWorkingHours(record.name, () => props.records.reload()),
    },
  ];
}

async function duplicate(record: WorkingHoursRecord) {
  try {
    const name = await duplicateWorkingHours(record);
    props.records.reload();
    activeWorkingHours.value = name;
  } catch (error) {
    toast.error(
      error?.messages?.[0] || __("Could not duplicate the working hours.")
    );
  }
}

const byRecord = computed(() => agentsByRecord(agents.value?.data ?? []));

function avatarsOf(record: string) {
  return (byRecord.value[record] ?? []).map((agent) => ({
    name: agent.name,
    label: agent.agent_name,
    image: agent.user_image,
  }));
}
</script>
