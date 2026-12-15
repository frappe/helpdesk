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
      <div class="flex flex-col gap-6">
        <Switch
          v-model="shiftsOn"
          :description="
            __(
              'Assign tickets to agents on shift first, preferring agents who work when the ticket is due. At shift end, a ticket due before its agent is back moves to a teammate on shift. Agents with no working hours get tickets at any time.'
            )
          "
          :disabled="shiftsEnabled.data == null"
        >
          <!-- the size of the other settings rows, e.g. General › Tickets -->
          <template #label>
            <span class="text-base-medium text-ink-gray-8">
              {{ __("Enable agent shifts") }}
            </span>
          </template>
        </Switch>
        <TabButtons v-model="tab" :options="tabs" class="w-fit" />
      </div>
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
        </div>
        <hr class="mx-2 mt-2 hidden md:block" />
        <ul>
          <li v-for="(record, index) in records.data" :key="record.name">
            <!-- the name button's overlay opens the record; "+n more" sits above it (z-10) -->
            <div
              class="relative grid min-h-14 w-full items-center gap-1 rounded-4 px-2 py-3 hover:bg-surface-sidebar md:gap-4"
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
          :aria-label="__('When no shift works')"
        >
          <h2 class="text-base-medium text-ink-gray-8">
            {{ __("When no shift works") }}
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
  <ConfirmDialog
    v-model="confirmingOff"
    :title="__('Turn off agent shifts')"
    :message="
      __(
        'Tickets will be assigned without agent working hours, and the shift-end job stops.'
      )
    "
    :on-confirm="() => saveShifts(false)"
  />
</template>

<script setup lang="ts">
import {
  Button,
  call,
  createResource,
  LoadingIndicator,
  Popover,
  Switch,
  TabButtons,
  toast,
} from "frappe-ui";
import { computed, ref } from "vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import MultipleAvatar from "@/components/MultipleAvatar.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import ShiftTimings from "./ShiftTimings.vue";
import {
  activeWorkingHours,
  agentsByRecord,
  dotClass,
  hoursWithoutShift,
  recordsOf,
  summarizeHours,
  useAgentHours,
} from "./workingHours";

const props = defineProps<{ records: any }>();
const tab = defineModel<string>("tab", { default: "list" });

const tabs = [
  { label: __("List"), value: "list" },
  { label: __("Coverage"), value: "coverage" },
];

const COLUMNS =
  "md:grid-cols-[minmax(9rem,3fr)_minmax(0,3fr)_minmax(10rem,4fr)]";

const shiftsEnabled = createResource({
  url: "frappe.client.get_single_value",
  params: { doctype: "HD Settings", field: "enable_agent_shifts" },
  auto: true,
});
const confirmingOff = ref(false);
// Turning off stops assignment by shift, so it waits for the confirmation.
const shiftsOn = computed({
  get: () => Boolean(shiftsEnabled.data),
  set(on: boolean) {
    if (on) saveShifts(true);
    else confirmingOff.value = true;
  },
});

async function saveShifts(on: boolean) {
  confirmingOff.value = false;
  try {
    await call("frappe.client.set_value", {
      doctype: "HD Settings",
      name: "HD Settings",
      fieldname: "enable_agent_shifts",
      value: on ? 1 : 0,
    });
    shiftsEnabled.setData(on ? 1 : 0);
  } catch (error) {
    toast.error(error?.messages?.[0] || __("Could not save the setting."));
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
