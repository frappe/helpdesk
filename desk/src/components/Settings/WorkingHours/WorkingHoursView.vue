<template>
  <SettingsLayoutBase
    :back-label="isNew ? __('New working hours') : savedName"
    :on-back="goBack"
    :dirty="isDirty"
  >
    <template #header-actions>
      <div class="flex gap-2">
        <Button
          :label="__('Save')"
          theme="gray"
          variant="solid"
          :disabled="!isNew && !isDirty"
          :loading="saving"
          @click="save"
        />
        <Dropdown v-if="!isNew" align="end" :options="actions">
          <Button icon="lucide-more-horizontal" :label="__('Options')" />
        </Dropdown>
      </div>
    </template>
    <template #content>
      <div
        v-if="record.loading"
        class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <!-- one tab left (a new record with shifts off): its bar alone says nothing -->
      <Tabs
        v-else
        v-model="tab"
        :tabs="tabs"
        :class="{ '[&_[role=tablist]]:hidden': tabs.length < 2 }"
      >
        <template #tab-label="{ tab: item }">
          <span class="flex items-center gap-2">
            {{ item.label }}
            <Badge v-if="item.count" theme="gray" size="sm">
              {{ item.count }}
            </Badge>
          </span>
        </template>
        <template #tab-panel="{ tab: panel }">
          <div class="pt-6">
            <template v-if="panel.value === 'configuration'">
              <div class="grid grid-cols-1 gap-4 md:grid-cols-[1fr_14rem]">
                <FormControl
                  v-model="doc.working_hours_name"
                  :label="__('Name')"
                  :placeholder="__('Morning')"
                  :error="errors.name"
                  size="sm"
                  variant="subtle"
                  required
                  maxlength="140"
                />
                <div class="flex flex-col gap-1.5">
                  <FormLabel :label="__('Color')" />
                  <Dropdown :options="colorOptions" match-trigger-width>
                    <template #default>
                      <Button
                        class="w-full justify-start"
                        :aria-label="__('Color')"
                      >
                        <template #prefix>
                          <span
                            class="size-2 shrink-0 rounded-full"
                            :class="dotClass(doc.color)"
                          />
                        </template>
                        {{ __(doc.color) }}
                        <template #suffix>
                          <span
                            class="lucide-chevron-down ms-auto size-4 text-ink-gray-5"
                          />
                        </template>
                      </Button>
                    </template>
                    <template #item-prefix="{ item }">
                      <span
                        class="size-2 shrink-0 rounded-full"
                        :class="dotClass(item.value)"
                      />
                    </template>
                  </Dropdown>
                </div>
              </div>
              <hr class="my-8" />
              <section class="flex flex-col gap-3" :aria-label="__('Hours')">
                <div class="flex flex-col gap-1">
                  <h2 class="text-md-semibold text-ink-gray-8">
                    {{ __("Hours") }}
                  </h2>
                  <p class="text-p-sm text-ink-gray-6">
                    {{
                      __(
                        "Set the days and times your team works. 00:00 as an end time means midnight. A row cannot go past midnight: split 22:00–06:00 into two days."
                      )
                    }}
                  </p>
                </div>
                <div>
                  <SlaWorkDaysList
                    :rows="doc.hours"
                    :error="errors.hours"
                    add-in-dialog
                  />
                </div>
              </section>
              <hr class="my-8" />
              <section class="flex flex-col gap-3" :aria-label="__('Holidays')">
                <div class="flex flex-col gap-1">
                  <h2 class="text-md-semibold text-ink-gray-8">
                    {{ __("Holidays") }}
                  </h2>
                  <p class="text-p-sm text-ink-gray-6">
                    {{
                      __(
                        "These hours do not work on the dates of this list: the SLA clock stops, and agents on these hours get no tickets. Edit the lists under Business Holidays."
                      )
                    }}
                  </p>
                </div>
                <Link
                  v-model="doc.holiday_list"
                  class="md:w-1/2"
                  doctype="HD Service Holiday List"
                  :placeholder="__('No holidays')"
                  :aria-label="__('Holiday list')"
                />
              </section>
            </template>
            <WorkingHoursAgents
              v-else-if="panel.value === 'agents' && agentHours"
              v-model="members"
              :agents="agentHours.data || []"
              :record="savedName"
              :records="workingHoursList.data || []"
            />
            <section
              v-else-if="panel.value === 'sla'"
              class="flex flex-col gap-3"
              :aria-label="__('SLA policies')"
            >
              <div class="flex flex-col gap-1">
                <p v-if="slaPolicies.length" class="text-p-sm text-ink-gray-6">
                  {{
                    __(
                      "These policies set due dates from these hours. Changes apply to new tickets."
                    )
                  }}
                </p>
                <p v-else-if="usage.data" class="text-p-sm text-ink-gray-6">
                  {{
                    __(
                      "No SLA policy uses these hours. Pick them in an SLA policy under"
                    )
                  }}
                  <button
                    type="button"
                    class="rounded-2 text-ink-gray-8 underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
                    @click="openSlaPolicy()"
                  >
                    {{ __("SLA Policies") }}</button
                  >.
                </p>
              </div>
              <div v-if="slaPolicies.length" class="-mx-2">
                <template v-for="(policy, index) in slaPolicies" :key="policy">
                  <button
                    type="button"
                    class="flex h-11 w-full items-center gap-3 rounded-4 px-2 text-start hover:bg-surface-gray-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
                    @click="openSlaPolicy(policy)"
                  >
                    <span
                      class="lucide-shield size-4 shrink-0 text-ink-gray-5"
                      aria-hidden="true"
                    />
                    <span
                      class="min-w-0 flex-1 truncate text-base font-medium text-ink-gray-8"
                      >{{ policy }}</span
                    >
                    <span
                      class="lucide-chevron-right size-4 shrink-0 text-ink-gray-5"
                      aria-hidden="true"
                    />
                  </button>
                  <hr v-if="index < slaPolicies.length - 1" class="mx-2" />
                </template>
              </div>
            </section>
          </div>
        </template>
      </Tabs>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import {
  Badge,
  Button,
  call,
  createResource,
  dialog,
  Dropdown,
  FormControl,
  FormLabel,
  LoadingIndicator,
  Tabs,
  toast,
} from "frappe-ui";
import { computed, onUnmounted, ref, watch } from "vue";
import Link from "@/components/frappe-ui/Link.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import SlaWorkDaysList from "../Sla/SlaWorkDaysList.vue";
import WorkingHoursAgents from "./WorkingHoursAgents.vue";
import { slaActiveScreen } from "@/stores/sla";
import { __ } from "@/translation";
import {
  disableSettingModalOutsideClick,
  setActiveSettingsTab,
} from "../settingsModal";
import {
  activeWorkingHours,
  deleteWorkingHours,
  dotClass,
  duplicateWorkingHours,
  COLORS,
  type HoursRow,
  recordsOf,
  useAgentHours,
  useWorkingHoursList,
  WEEKDAYS,
  whileAgentShifts,
} from "./workingHours";

const DOCTYPE = "HD Working Hours";

const props = defineProps<{ name: string }>();
const emit = defineEmits<{ saved: [] }>();

// The record's name once it exists: a retry after a failed agents save updates it, not inserts again.
const savedName = ref(props.name);
const isNew = computed(() => !savedName.value);
const doc = ref({
  working_hours_name: "",
  color: "Blue",
  holiday_list: "",
  hours: WEEKDAYS.slice(0, 5).map(
    (workday): HoursRow => ({
      workday,
      start_time: "09:00:00",
      end_time: "17:00:00",
    })
  ),
});
const initial = ref(JSON.stringify(doc.value));
const agentHours = whileAgentShifts(useAgentHours);
const workingHoursList = useWorkingHoursList();
const savedMembers = computed<string[]>(() =>
  (agentHours.value?.data ?? [])
    .filter((agent) => recordsOf(agent).includes(savedName.value))
    .map((agent) => agent.name)
);
// null until the user adds or removes an agent; the agents' links are the source.
const editedMembers = ref<string[] | null>(null);
const members = computed({
  get: () => editedMembers.value ?? savedMembers.value,
  set: (names: string[]) => (editedMembers.value = names),
});
const membersChanged = computed(
  () =>
    members.value.length !== savedMembers.value.length ||
    members.value.some((name) => !savedMembers.value.includes(name))
);
const isDirty = computed(
  () => JSON.stringify(doc.value) !== initial.value || membersChanged.value
);
const errors = ref({ name: "", hours: "" });
const saving = ref(false);

const record = createResource({
  url: "frappe.client.get",
  params: { doctype: DOCTYPE, name: props.name },
  auto: Boolean(props.name),
  onSuccess(data) {
    doc.value = {
      working_hours_name: data.working_hours_name,
      color: data.color,
      holiday_list: data.holiday_list || "",
      hours: data.hours,
    };
    initial.value = JSON.stringify(doc.value);
  },
});

// Frappe's own link lookup, so it counts every DocType that links these hours.
const usage = createResource({
  url: "frappe.desk.form.linked_with.get",
  makeParams: () => ({ doctype: DOCTYPE, docname: savedName.value }),
  auto: Boolean(props.name),
});
const slaPolicies = computed<string[]>(() =>
  (usage.data?.["HD Service Level Agreement"]?.docs ?? []).map(
    (policy) => policy.name
  )
);

const tab = ref("configuration");
const tabs = computed(() => [
  { value: "configuration", label: __("Configuration") },
  ...(agentHours.value
    ? [{ value: "agents", label: __("Agents"), count: members.value.length }]
    : []),
  ...(isNew.value
    ? []
    : [
        {
          value: "sla",
          label: __("SLA policies"),
          count: slaPolicies.value.length,
        },
      ]),
]);

const colorOptions = Object.keys(COLORS).map((color) => ({
  label: __(color),
  value: color,
  onClick: () => (doc.value.color = color),
}));

async function save() {
  if (!validate()) return;
  saving.value = true;
  try {
    // Taken before the save: after a rename the cached agent links still name the old record.
    const changes = memberChanges();
    const name = savedName.value ? await update() : await insert();
    if (changes) await saveMembers(name, changes);
    toast.success(__("Working hours saved."));
    emit("saved");
    if (name === props.name) record.reload();
    else activeWorkingHours.value = name;
  } catch (error) {
    toast.error(
      error?.messages?.[0] || __("Could not save the working hours.")
    );
  } finally {
    saving.value = false;
  }
}

/** The agents to link and unlink; null when there is nothing to write. */
function memberChanges(): { add: string[]; remove: string[] } | null {
  // Shifts turned off meanwhile: the saved links are unknown, so writing could re-add agents.
  if (!agentHours.value || !membersChanged.value) return null;
  return {
    add: members.value.filter((agent) => !savedMembers.value.includes(agent)),
    remove: savedMembers.value.filter(
      (agent) => !members.value.includes(agent)
    ),
  };
}

/** Links and unlinks agents on the HD Agent field; their other hours stay. */
async function saveMembers(
  name: string,
  changes: { add: string[]; remove: string[] }
) {
  await call("helpdesk.api.working_hours.update_agents", {
    working_hours: name,
    ...changes,
  });
  await agentHours.value?.reload();
  editedMembers.value = null;
}

function validate() {
  errors.value = {
    name: doc.value.working_hours_name.trim() ? "" : __("Enter a name."),
    hours: doc.value.hours.length ? "" : __("Add at least one workday."),
  };
  const valid = !errors.value.name && !errors.value.hours;
  // both fields live on the first tab
  if (!valid) tab.value = "configuration";
  return valid;
}

async function insert(): Promise<string> {
  const saved = await call("frappe.client.insert", {
    doc: {
      doctype: DOCTYPE,
      ...doc.value,
      working_hours_name: doc.value.working_hours_name.trim(),
    },
  });
  savedName.value = saved.name;
  // Only the agents stay unsaved if their save fails next.
  initial.value = JSON.stringify(doc.value);
  emit("saved");
  return saved.name;
}

/** Write the fields, then rename: a failed rename leaves a valid record under its old name. */
async function update(): Promise<string> {
  await call("frappe.client.set_value", {
    doctype: DOCTYPE,
    name: savedName.value,
    fieldname: {
      color: doc.value.color,
      holiday_list: doc.value.holiday_list,
      hours: doc.value.hours,
    },
  });
  const newName = doc.value.working_hours_name.trim();
  if (newName === savedName.value) return savedName.value;
  // The fields are saved now; if the rename fails, only the name stays unsaved.
  initial.value = JSON.stringify({
    ...doc.value,
    working_hours_name: savedName.value,
  });
  emit("saved");
  savedName.value = await call("frappe.client.rename_doc", {
    doctype: DOCTYPE,
    old_name: savedName.value,
    new_name: newName,
  });
  return savedName.value;
}

const actions = [
  {
    label: __("Duplicate"),
    icon: "lucide-copy",
    onClick: () =>
      confirmLeave(
        duplicate,
        __("Duplicate the saved hours? Unsaved changes will be lost.")
      ),
  },
  {
    label: __("Delete"),
    icon: "lucide-trash-2",
    theme: "red" as const,
    onClick: confirmDelete,
  },
];

/** Copies the saved record, so unsaved edits stay out of the copy. */
async function duplicate() {
  try {
    const name = await duplicateWorkingHours({
      ...record.data,
      name: savedName.value,
    });
    emit("saved");
    activeWorkingHours.value = name;
  } catch (error) {
    toast.error(
      error?.messages?.[0] || __("Could not duplicate the working hours.")
    );
  }
}

function confirmDelete() {
  deleteWorkingHours(savedName.value, () => {
    emit("saved");
    leave();
  });
}

function goBack() {
  confirmLeave(
    leave,
    __("Are you sure you want to go back? Unsaved changes will be lost.")
  );
}

function confirmLeave(next: () => void, message: string) {
  if (!isDirty.value) return next();
  dialog.confirm({ title: __("Unsaved changes"), message, onConfirm: next });
}

function leave() {
  activeWorkingHours.value = null;
}

// No name opens the SLA Policies list, not the policy it showed last.
function openSlaPolicy(name?: string) {
  setActiveSettingsTab(
    "SLA Policies",
    () =>
      (slaActiveScreen.value = name
        ? { screen: "view", data: { name }, fetchData: true }
        : { screen: "list", data: null, fetchData: true })
  );
}

watch(isDirty, (dirty) => (disableSettingModalOutsideClick.value = dirty));

onUnmounted(() => (disableSettingModalOutsideClick.value = false));
</script>
