<template>
  <div>
    <List :row-height="32" divider="none">
      <ListRows
        :items="agentStatusStore.statusOptions"
        :row-key="(option) => option"
        v-slot="{ item: option }"
      >
        <ListRow
          :aria-pressed="option === agentStatusStore.myStatus"
          @click="pickStatus(option)"
        >
          <ListCell>
            <span
              class="size-2 rounded-full"
              :class="agentStatusStore.statusColor(option)"
              aria-hidden="true"
            />
          </ListCell>
          <ListCell>
            <span
              class="truncate text-base text-ink-gray-8"
              :title="__(option)"
            >
              {{ __(option) }}
            </span>
          </ListCell>
          <ListCell>
            <span
              v-if="option === agentStatusStore.myStatus"
              class="lucide-check size-4 text-ink-gray-7"
              aria-hidden="true"
            />
          </ListCell>
        </ListRow>
      </ListRows>
    </List>

    <!-- each section grows from 0fr so the menu eases to its new height -->
    <Transition v-bind="expandTransition">
      <div
        v-if="agentStatusStore.statusCanExpire(agentStatusStore.myStatus)"
        class="grid grid-rows-[1fr]"
      >
        <div class="min-h-0 min-w-0">
          <div
            class="mt-1 border-t border-outline-gray-1 pb-2.5 pl-3 pr-1 pt-2.5"
          >
            <div class="flex items-center justify-between gap-2">
              <p class="text-base text-ink-gray-7">{{ __("Clear after") }}</p>
              <Dropdown :options="clearAfterOptions" align="end">
                <template #item-suffix="{ item }">
                  <span
                    v-if="item.endTime"
                    class="ml-auto shrink-0 pl-4 text-sm tabular-nums text-ink-gray-5"
                  >
                    {{ item.endTime }}
                  </span>
                </template>
                <Button
                  variant="ghost"
                  icon-right="lucide-chevron-down"
                  @focus="onClearAfterFocus"
                >
                  <!-- old and new label share one cell so they cross-fade -->
                  <span class="grid justify-items-end">
                    <Transition
                      enter-active-class="transition-opacity duration-200 ease-out motion-reduce:transition-none"
                      leave-active-class="transition-opacity duration-150 ease-in motion-reduce:transition-none"
                      enter-from-class="opacity-0"
                      leave-to-class="opacity-0"
                    >
                      <span :key="clearAfterLabel" class="[grid-area:1/1]">
                        {{ clearAfterLabel }}
                      </span>
                    </Transition>
                  </span>
                </Button>
              </Dropdown>
            </div>

            <Transition v-bind="expandTransition">
              <div v-if="isCustom" class="grid grid-rows-[1fr]">
                <div class="min-h-0 min-w-0">
                  <!-- boxes span the status rows' hover; text and chevrons keep the rows' insets -->
                  <div
                    class="-ml-3 -mr-1 grid grid-cols-[1fr_7rem] gap-2 pt-1.5 [&_.lucide-chevron-down]:mr-1 [&_input]:pl-3"
                  >
                    <DatePicker
                      ref="datePicker"
                      v-model="customDate"
                      @update:model-value="openPicker(() => timePicker)"
                      :aria-label="__('Date')"
                      :min="today"
                    />
                    <TimePicker
                      ref="timePicker"
                      v-model="customTime"
                      :aria-label="__('Time')"
                      :min="customDate === today ? nowTime : undefined"
                    />
                  </div>
                </div>
              </div>
            </Transition>

            <Transition v-bind="expandTransition">
              <div v-if="resetSentence" class="grid grid-rows-[1fr]">
                <div class="min-h-0 min-w-0">
                  <!-- old and new sentence share one cell so they slide past each other -->
                  <p class="grid pt-2 text-p-sm text-ink-gray-5">
                    <Transition
                      enter-active-class="motion-safe:transition motion-safe:duration-200 motion-safe:ease-out"
                      leave-active-class="motion-safe:transition motion-safe:duration-200 motion-safe:ease-out"
                      enter-from-class="translate-y-1 opacity-0"
                      leave-to-class="-translate-y-1 opacity-0"
                    >
                      <span :key="resetSentence" class="[grid-area:1/1]">
                        {{ resetSentence }}
                      </span>
                    </Transition>
                  </p>
                </div>
              </div>
            </Transition>
          </div>
        </div>
      </div>
    </Transition>
  </div>
</template>

<script setup lang="ts">
import { useAgentStatusStore } from "@/stores/agentStatus";
import { useAuthStore } from "@/stores/auth";
import {
  expiryPhrase,
  expiryPresets,
  formatExpiry,
  type ExpiryPreset,
} from "@/stores/statusExpiry";
import { __ } from "@/translation";
import { useNow } from "@vueuse/core";
import {
  Button,
  DatePicker,
  dayjs,
  dayjsLocal,
  Dropdown,
  TimePicker,
} from "frappe-ui";
import { List, ListCell, ListRow, ListRows } from "frappe-ui/list";
import { computed, ref, useTemplateRef } from "vue";

const props = defineProps<{
  /** Opens on the custom date and time fields. */
  startCustom?: boolean;
}>();
const emit = defineEmits<{ close: [] }>();

const expandTransition = {
  enterActiveClass:
    "transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none [&>*]:overflow-hidden",
  enterFromClass: "!grid-rows-[0fr] opacity-0",
  leaveActiveClass:
    "transition-[grid-template-rows,opacity] duration-200 ease-in motion-reduce:transition-none [&>*]:overflow-hidden",
  leaveToClass: "!grid-rows-[0fr] opacity-0",
};

const agentStatusStore = useAgentStatusStore();
const authStore = useAuthStore();

const CUSTOM = "custom";
const DATE_FORMAT = "YYYY-MM-DD";
const TIME_FORMAT = "HH:mm:ss";

const presets = expiryPresets();

// re-read every 30s so the end time beside each preset stays current
const now = useNow({ interval: 30_000 });
const localNow = computed(() => {
  void now.value;
  return dayjsLocal();
});
const today = computed(() => localNow.value.format(DATE_FORMAT));
const nowTime = computed(() => localNow.value.format(TIME_FORMAT));

// keeps the fields open after "Custom" is picked until the save lands
const isCustomPicked = ref(props.startCustom);
const isCustom = computed(
  () => isCustomPicked.value || agentStatusStore.isExpiryPicked(CUSTOM)
);

const activePreset = computed(() =>
  presets.find(agentStatusStore.isExpiryPresetActive)
);

// a timer no preset made in this session reads as custom; the sentence below says when
const clearAfterLabel = computed(() =>
  activePreset.value && !isCustom.value
    ? activePreset.value.label
    : __("Custom")
);

const clearAfterOptions = computed(() => {
  void localNow.value;
  return [
    {
      group: __("Presets"),
      hideLabel: true,
      options: presets.map((preset) => {
        const at = preset.expiresOn();
        return {
          label: preset.label,
          endTime: at ? formatExpiry(at) : undefined,
          selected: !isCustom.value && activePreset.value === preset,
          onClick: () => pickPreset(preset),
        };
      }),
    },
    {
      group: __("Custom"),
      hideLabel: true,
      options: [
        {
          label: __("Custom"),
          icon: "lucide-calendar",
          selected: isCustom.value,
          onClick: pickCustom,
        },
      ],
    },
  ];
});

const resetSentence = computed(() => {
  const phrase = expiryPhrase(agentStatusStore.myStatusExpiresOn);
  if (!phrase) return "";
  return __("Back to {0} {1}.", [__(authStore.defaultAgentStatus), phrase]);
});

// the custom time on the agent's clock: tomorrow 9:00 AM until one is saved
const customAt = computed(() => {
  const expiresOn = agentStatusStore.myStatusExpiresOn;
  if (agentStatusStore.isExpiryPicked(CUSTOM) && expiresOn) {
    return dayjsLocal(expiresOn);
  }
  return localNow.value.add(1, "day").hour(9).minute(0).second(0);
});

// a picked date waits for the time; the time saves both
const draftDate = ref("");
const customDate = computed({
  get: () => draftDate.value || customAt.value.format(DATE_FORMAT),
  set: (date: string) => (draftDate.value = date),
});

const customTime = computed({
  get: () => customAt.value.format(TIME_FORMAT),
  set: (time: string) => {
    saveCustom(customDate.value, time);
    draftDate.value = "";
  },
});

function saveCustom(date: string, time: string) {
  if (!date || !time) return;
  const local = `${date} ${time}`;
  const timezone = window.timezone?.user;
  const at = timezone ? dayjs.tz(local, timezone) : dayjs(local);
  // the server refuses a time already past
  if (!at.isAfter(dayjs())) return;
  agentStatusStore.setMyStatusExpiry(at, CUSTOM);
}

// Custom opens the date, a date opens the time; wait out the closing picker's own refocus
const datePicker = useTemplateRef("datePicker");
const timePicker = useTemplateRef("timePicker");
// read late: the date field only renders once Custom is picked
function openPicker(getPicker: () => { focus(): void; open(): void } | null) {
  setTimeout(() => {
    const picker = getPicker();
    picker?.focus();
    picker?.open();
  });
}

function pickPreset(preset: ExpiryPreset) {
  isCustomPicked.value = false;
  draftDate.value = "";
  agentStatusStore.applyExpiryPreset(preset);
}

// the menu hands focus back to its button after it closes; pass it on to the date
let isDateFocusPending = false;
function pickCustom() {
  isCustomPicked.value = true;
  isDateFocusPending = true;
}

function onClearAfterFocus() {
  if (!isDateFocusPending) return;
  isDateFocusPending = false;
  openPicker(() => datePicker.value);
}

// stays open on an away status, so the timer can be picked next
function pickStatus(option: string) {
  isCustomPicked.value = false;
  draftDate.value = "";
  agentStatusStore.setMyStatus(option);
  if (!agentStatusStore.statusCanExpire(option)) emit("close");
}
</script>
