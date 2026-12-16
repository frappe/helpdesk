<template>
  <SettingsLayoutBase
    :title="__('Working Hours')"
    :description="
      __(
        'Set the hours when agents work. SLA policies and auto-assignment use them.'
      )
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
    <template #header-bottom>
      <TabButtons v-model="tab" :options="tabs" class="w-fit" />
    </template>
    <template #content>
      <div
        v-if="records.loading && !records.data"
        class="flex justify-center py-10"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <p
        v-else-if="!records.data?.length"
        class="rounded-6 border border-dashed border-outline-gray-2 px-3 py-10 text-center text-p-sm text-ink-gray-5"
      >
        {{ __("No working hours yet. Click New to add the first one.") }}
      </p>
      <div v-else-if="tab === 'list'" class="-mx-2">
        <div
          class="hidden gap-4 px-2 text-sm text-ink-gray-5 md:grid"
          :class="COLUMNS"
        >
          <span>{{ __("Name") }}</span>
          <span>{{ __("Hours") }}</span>
          <span>{{ __("Agents") }}</span>
          <span />
        </div>
        <hr class="mx-2 mt-2 hidden md:block" />
        <ul>
          <li v-for="(record, index) in records.data" :key="record.name">
            <!-- the name button's overlay opens the record; "+n more" and "..." sit above it (z-10) -->
            <div
              class="relative grid min-h-14 w-full items-center gap-1 rounded-4 py-3 pe-10 ps-2 hover:bg-surface-sidebar md:gap-4 md:pe-2"
              :class="COLUMNS"
            >
              <span
                class="flex min-w-0 items-center gap-2 text-base-medium text-ink-gray-8"
              >
                <span
                  class="size-2.5 shrink-0 rounded-1"
                  :class="dotClass(record.color)"
                />
                <button
                  type="button"
                  class="min-w-0 break-words text-start outline-none after:absolute after:inset-0 after:rounded-4 focus-visible:after:ring-2 focus-visible:after:ring-outline-gray-3"
                  @click="activeWorkingHours = record.name"
                >
                  {{ record.name }}
                </button>
              </span>
              <span
                class="flex min-w-0 flex-wrap gap-x-1 text-sm text-ink-gray-7"
              >
                <span
                  v-for="(group, groupIndex) in summarizeHours(record.hours)"
                  :key="group"
                  class="whitespace-nowrap"
                >
                  {{ groupIndex ? ` · ${group}` : group }}
                </span>
              </span>
              <span
                v-if="agentsOf(record.name).all.length"
                class="flex min-w-0 items-center text-sm text-ink-gray-7"
              >
                <MultipleAvatar
                  :avatars="agentsOf(record.name).avatars"
                  class="shrink-0"
                  hide-name
                />
                <span class="min-w-0">
                  {{ agentsOf(record.name).names }}
                  <!-- a click popover, not a tooltip: touch screens have no hover -->
                  <Popover v-if="agentsOf(record.name).rest" align="start">
                    <template #trigger>
                      <button
                        type="button"
                        class="relative z-10 whitespace-nowrap rounded-2 text-ink-gray-5 outline-none hover:text-ink-gray-8 focus-visible:ring-2 focus-visible:ring-outline-gray-3"
                      >
                        {{
                          __("+{0} more", [
                            String(agentsOf(record.name).all.length - 2),
                          ])
                        }}
                      </button>
                    </template>
                    <p class="max-w-64 p-2 text-sm text-ink-gray-8">
                      {{ agentsOf(record.name).rest }}
                    </p>
                  </Popover>
                </span>
              </span>
              <span v-else class="text-sm text-ink-gray-5">
                {{ __("No agents") }}
              </span>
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
        <section
          class="flex flex-col gap-2 rounded-6 border border-outline-gray-2 p-4"
          :aria-label="__('Non-working hours')"
        >
          <h2 class="text-base-medium text-ink-gray-8">
            {{ __("Non-working hours") }}
          </h2>
          <div
            v-for="group in gaps"
            :key="group.days"
            class="flex gap-3 text-sm"
          >
            <span class="w-19 shrink-0 font-medium text-ink-gray-8">
              {{ group.days }}
            </span>
            <span class="text-ink-gray-7">{{ group.text }}</span>
          </div>
          <p v-if="!gaps.length" class="text-p-sm text-ink-gray-5">
            {{ __("A shift works in every hour of the week.") }}
          </p>
          <p v-if="anyTimeCount" class="text-p-sm text-ink-gray-6">
            {{
              anyTimeCount === 1
                ? __(
                    "1 agent has no working hours. They can get tickets at any time."
                  )
                : __(
                    "{0} agents have no working hours. They can get tickets at any time.",
                    [String(anyTimeCount)]
                  )
            }}
          </p>
        </section>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import {
  Button,
  Dropdown,
  LoadingIndicator,
  Popover,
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
  dotClass,
  duplicateWorkingHours,
  hoursWithoutShift,
  recordsOf,
  summarizeHours,
  useAgentHours,
  type WorkingHoursRecord,
} from "./workingHours";

const props = defineProps<{ records: any }>();
const tab = defineModel<string>("tab", { default: "list" });

const tabs = [
  { label: __("List"), value: "list" },
  { label: __("Coverage"), value: "coverage" },
];

// The last column is the row's "..." menu button.
const COLUMNS =
  "md:grid-cols-[minmax(9rem,3fr)_minmax(0,3fr)_minmax(10rem,4fr)_1.75rem]";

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

const gaps = computed(() => hoursWithoutShift(props.records.data ?? []));

const agents = useAgentHours();
const byRecord = computed(() => agentsByRecord(agents.data ?? []));
const anyTimeCount = computed(
  () => (agents.data ?? []).filter((agent) => !recordsOf(agent).length).length
);

/** 1–3 agents show all; 4 or more show 2 and "+n more" with the rest on click. */
function agentsOf(record: string) {
  const all = byRecord.value[record] ?? [];
  const shown = all.length > 3 ? all.slice(0, 2) : all;
  return {
    all,
    avatars: shown.map((agent) => ({
      name: agent.name,
      label: agent.agent_name,
      image: agent.user_image,
    })),
    names: shown.map((agent) => agent.agent_name).join(", "),
    rest: all
      .slice(shown.length)
      .map((agent) => agent.agent_name)
      .join(", "),
  };
}
</script>
