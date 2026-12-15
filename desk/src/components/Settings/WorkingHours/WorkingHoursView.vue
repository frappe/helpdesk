<template>
  <SettingsLayoutBase
    :back-label="isNew ? __('New working hours') : savedName"
    :on-back="goBack"
    :dirty="isDirty"
  >
    <template #header-actions>
      <div class="flex gap-2">
        <Button
          v-if="!isNew"
          :label="__('Delete')"
          theme="red"
          variant="subtle"
          :loading="usage.loading"
          @click="confirmDelete"
        />
        <Button
          :label="__('Save')"
          theme="gray"
          variant="solid"
          :disabled="!isNew && !isDirty"
          :loading="saving"
          @click="save"
        />
      </div>
    </template>
    <template #content>
      <div v-if="record.loading" class="flex justify-center py-10">
        <LoadingIndicator class="w-4" />
      </div>
      <div v-else class="flex flex-col gap-8">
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
                <Button class="w-full justify-start" :aria-label="__('Color')">
                  <template #prefix>
                    <span
                      class="size-2.5 rounded-1"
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
                  class="size-2.5 rounded-1"
                  :class="dotClass(item.value)"
                />
              </template>
            </Dropdown>
          </div>
        </div>
        <div class="flex flex-col gap-3">
          <div class="flex flex-col gap-1">
            <h2 class="text-md-semibold text-ink-gray-8">{{ __("Hours") }}</h2>
            <p class="text-p-sm text-ink-gray-6">
              {{
                __(
                  "00:00 as an end time means midnight. A row cannot go past midnight: split 22:00–06:00 into two days."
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
        </div>
        <WorkingHoursAgents
          v-model="members"
          :agents="agentHours.data || []"
          :record="savedName"
          :records="workingHoursList.data || []"
        />
        <div v-if="!isNew" class="flex flex-col gap-3">
          <h2 class="text-md-semibold text-ink-gray-8">
            {{ __("SLA policies on these hours") }}
            <span class="font-normal text-ink-gray-5"
              >· {{ slaPolicies.length }}</span
            >
          </h2>
          <div
            v-if="slaPolicies.length"
            class="flex flex-wrap items-center gap-1.5"
          >
            <Button
              v-for="policy in slaPolicies.slice(0, 3)"
              :key="policy"
              :label="policy"
              size="sm"
              @click="openSlaPolicy(policy)"
            />
            <Tooltip
              v-if="slaPolicies.length > 3"
              :text="slaPolicies.slice(3).join(', ')"
            >
              <!-- a button, so the rest is reachable by keyboard too -->
              <Button
                size="sm"
                variant="ghost"
                :label="__('+{0} more', [String(slaPolicies.length - 3)])"
              />
            </Tooltip>
          </div>
          <p class="text-p-sm text-ink-gray-6">
            {{
              slaPolicies.length
                ? __(
                    "A change to these hours changes the due dates of new tickets on these policies."
                  )
                : __(
                    "No SLA policy uses these hours. Link them on an SLA policy."
                  )
            }}
          </p>
        </div>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import {
  Button,
  call,
  createResource,
  dialog,
  Dropdown,
  FormControl,
  FormLabel,
  LoadingIndicator,
  toast,
  Tooltip,
} from "frappe-ui";
import { computed, onUnmounted, ref, watch } from "vue";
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
  dotClass,
  COLORS,
  type HoursRow,
  recordsOf,
  useAgentHours,
  useWorkingHoursList,
  WEEKDAYS,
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
  hours: WEEKDAYS.slice(0, 5).map(
    (workday): HoursRow => ({
      workday,
      start_time: "09:00:00",
      end_time: "17:00:00",
    })
  ),
});
const initial = ref(JSON.stringify(doc.value));
const agentHours = useAgentHours();
const workingHoursList = useWorkingHoursList();
const savedMembers = computed<string[]>(() =>
  (agentHours.data ?? [])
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
// Each DocType maps to { docs, hidden_count }; hidden ones still count as users.
const slaPolicies = computed<string[]>(() =>
  (usage.data?.["HD Service Level Agreement"]?.docs ?? []).map(
    (policy) => policy.name
  )
);
const linkCount = (doctype: string) =>
  (usage.data?.[doctype]?.docs?.length ?? 0) +
  (usage.data?.[doctype]?.hidden_count ?? 0);

const colorOptions = Object.keys(COLORS).map((color) => ({
  label: __(color),
  value: color,
  onClick: () => (doc.value.color = color),
}));

async function save() {
  if (!validate()) return;
  saving.value = true;
  try {
    const name = savedName.value ? await update() : await insert();
    await saveMembers(name);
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

/** Links and unlinks agents on the HD Agent field; their other hours stay. */
async function saveMembers(name: string) {
  if (!membersChanged.value) return;
  await call(
    "helpdesk.helpdesk.doctype.hd_working_hours.hd_working_hours.update_agents",
    {
      working_hours: name,
      add: members.value.filter((agent) => !savedMembers.value.includes(agent)),
      remove: savedMembers.value.filter(
        (agent) => !members.value.includes(agent)
      ),
    }
  );
  await agentHours.reload();
  editedMembers.value = null;
}

function validate() {
  errors.value = {
    name: doc.value.working_hours_name.trim() ? "" : __("Enter a name."),
    hours: doc.value.hours.length ? "" : __("Add at least one workday."),
  };
  return !errors.value.name && !errors.value.hours;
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
    fieldname: { color: doc.value.color, hours: doc.value.hours },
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

async function confirmDelete() {
  await usage.reload();
  const users = usageText();
  if (users) {
    const message = users.single
      ? __('{0} uses "{1}". Move it to other working hours first.', [
          users.text,
          savedName.value,
        ])
      : __('{0} use "{1}". Move them to other working hours first.', [
          users.text,
          savedName.value,
        ]);
    dialog.confirm({
      title: __("Cannot delete"),
      message,
      actions: [
        { label: __("OK"), variant: "solid", onClick: ({ close }) => close() },
      ],
    });
    return;
  }
  dialog.danger({
    title: __("Delete working hours"),
    message: __('Delete "{0}"? This cannot be undone.', [savedName.value]),
    onConfirm: async () => {
      await call("frappe.client.delete", {
        doctype: DOCTYPE,
        name: savedName.value,
      });
      toast.success(__("Working hours deleted."));
      emit("saved");
      leave();
    },
  });
}

/** e.g. "2 agents and 1 SLA policy", or null when nothing links these hours; single picks "uses" over "use". */
function usageText() {
  const agents = linkCount("HD Agent");
  const policies = linkCount("HD Service Level Agreement");
  if (!agents && !policies) return null;
  const text = [
    agents &&
      (agents === 1 ? __("1 agent") : __("{0} agents", [String(agents)])),
    policies &&
      (policies === 1
        ? __("1 SLA policy")
        : __("{0} SLA policies", [String(policies)])),
  ]
    .filter(Boolean)
    .join(__(" and "));
  return { text, single: agents + policies === 1 };
}

function goBack() {
  if (!isDirty.value) return leave();
  dialog.confirm({
    title: __("Unsaved changes"),
    message: __(
      "Are you sure you want to go back? Unsaved changes will be lost."
    ),
    onConfirm: leave,
  });
}

function leave() {
  activeWorkingHours.value = null;
}

function openSlaPolicy(name: string) {
  setActiveSettingsTab(
    "SLA Policies",
    () =>
      (slaActiveScreen.value = {
        screen: "view",
        data: { name },
        fetchData: true,
      })
  );
}

watch(isDirty, (dirty) => (disableSettingModalOutsideClick.value = dirty));

onUnmounted(() => (disableSettingModalOutsideClick.value = false));
</script>
