<template>
  <SettingsLayoutBase :title="__('Working Hours')">
    <template #description>
      <p class="text-base text-ink-gray-6">
        {{
          counts
            ? __(
                "Set the hours when agents work. SLA policies and auto-assignment use them. Learn more about Working Hours "
              )
            : __(
                "Set the hours when your team works. SLA policies use them. Learn more about Working Hours "
              )
        }}
        <a
          href="https://docs.frappe.io/helpdesk/working-hours"
          target="_blank"
          class="underline"
          >{{ __("here.") }}
        </a>
      </p>
    </template>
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
    <!-- with shifts off there are no tabs, and the time zone alone looks out of place -->
    <template v-if="counts" #header-bottom>
      <div class="flex flex-wrap items-center gap-4">
        <TabButtons v-model="tab" :options="tabs" class="w-fit" />
        <Tooltip
          v-if="timezone"
          :text="__('All times are in the site\'s timezone')"
        >
          <!-- focusable, so the keyboard also shows the tooltip -->
          <span
            tabindex="0"
            class="flex items-center gap-1.5 rounded-2 text-sm text-ink-gray-5 outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
          >
            <LucideGlobe class="size-4 shrink-0" />
            {{ timezone }}
          </span>
        </Tooltip>
      </div>
    </template>
    <template #content>
      <div
        v-if="records.list.loading && !records.data"
        class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <EmptyState
        v-else-if="records.list.error && !records.data"
        variant="badge"
        :title="__('Could not load the working hours')"
        :description="__('Try again in a moment.')"
        :actions="[{ label: __('Try again'), onClick: () => records.reload() }]"
      />
      <p
        v-else-if="!records.data?.length"
        class="rounded-6 border border-dashed border-outline-gray-2 px-3 py-10 text-center text-p-sm text-ink-gray-5"
      >
        {{ __("No working hours yet. Click New to add the first one.") }}
      </p>
      <div v-else-if="tab === 'list' || !counts" class="-mx-2">
        <div
          class="hidden gap-4 px-2 text-sm text-ink-gray-5 md:grid"
          :class="columns"
        >
          <span>{{ __("Name") }}</span>
          <span>{{ __("Hours") }}</span>
          <span v-if="counts">{{ __("Agents") }}</span>
          <span />
        </div>
        <hr class="mx-2 mt-2 hidden md:block" />
        <ul>
          <li v-for="(record, index) in records.data" :key="record.name">
            <!-- the name button's overlay opens the record; the "..." sits above it (z-10) -->
            <div
              class="group relative grid min-h-16 w-full items-center gap-1 rounded-4 py-4 pe-10 ps-2 hover:bg-surface-sidebar md:gap-4 md:pe-2"
              :class="columns"
            >
              <span
                class="flex min-w-0 items-center gap-2 text-base-medium text-ink-gray-8"
              >
                <span
                  class="size-2 shrink-0 rounded-full"
                  :class="dotClass(record.color)"
                />
                <button
                  type="button"
                  class="min-w-0 truncate text-start outline-none after:absolute after:inset-0 after:rounded-4 focus-visible:after:ring-2 focus-visible:after:ring-outline-gray-3"
                  :title="record.name"
                  @click="activeWorkingHours = record.name"
                >
                  {{ record.name }}
                </button>
                <Badge
                  v-if="isWorkingAt(record, now, holidayListsToday)"
                  theme="gray"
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
              <span
                v-if="counts"
                class="flex items-center gap-1.5 text-sm text-ink-gray-7"
              >
                <LucideUsers class="size-4 shrink-0 text-ink-gray-5" />
                {{ agentCount(counts.data?.[record.name] ?? 0) }}
              </span>
              <!-- below md the columns stack, so the menu pins to the row's top end.
                   On md and up it shows on hover or focus, and while its menu is open -->
              <Dropdown
                align="end"
                :options="rowActions(record)"
                @update:open="(open) => open && (isConfirmingDelete = false)"
              >
                <Button
                  icon="lucide-more-horizontal"
                  variant="ghost"
                  :label="__('Options')"
                  class="absolute end-2 top-3 z-10 focus-visible:opacity-100 aria-expanded:opacity-100 md:relative md:end-auto md:top-auto md:opacity-0 md:group-hover:opacity-100"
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
          :agent-counts="counts?.data ?? {}"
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
  Tooltip,
} from "frappe-ui";
import { computed, ref } from "vue";
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import LucideGlobe from "~icons/lucide/globe";
import LucideUsers from "~icons/lucide/users";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import { ConfirmDelete } from "@/utils";
import ShiftTimings from "./ShiftTimings.vue";
import {
  activeWorkingHours,
  agentCount,
  deleteWorkingHours,
  describeHours,
  dotClass,
  duplicateWorkingHours,
  isWorkingAt,
  summarizeHours,
  useAgentCounts,
  useHolidayListsOn,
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

const counts = whileAgentShifts(useAgentCounts);
const now = useWeekNow();
const holidayListsToday = useHolidayListsOn(computed(() => now.value.date));
const timezone = window.timezone?.system;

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
  counts.value
    ? "md:grid-cols-[minmax(9rem,4fr)_minmax(0,5fr)_minmax(6rem,2fr)_1.75rem]"
    : "md:grid-cols-[minmax(9rem,4fr)_minmax(0,7fr)_1.75rem]"
);

// one menu is open at a time, and opening one resets this
const isConfirmingDelete = ref(false);

function rowActions(record: WorkingHoursRecord) {
  return [
    {
      label: __("Duplicate"),
      icon: "lucide-copy",
      onClick: () => duplicate(record),
    },
    ...ConfirmDelete({
      isConfirmingDelete,
      onConfirmDelete: () => remove(record),
    }),
  ];
}

async function remove(record: WorkingHoursRecord) {
  try {
    await deleteWorkingHours(record.name, () => props.records.reload());
  } catch (error) {
    toast.error(
      error?.messages?.[0] || __("Could not delete the working hours.")
    );
  }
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
</script>
