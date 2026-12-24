<template>
  <Tabs v-model="tab" class="flex h-full w-full flex-col">
    <SettingsLayoutBase
      :back-label="__('Ticket summary')"
      :on-back="goBack"
      :dirty="isDirty"
    >
      <template #header-actions>
        <div v-if="tab === 'settings'" class="flex items-center gap-4">
          <div v-if="form" class="flex items-center gap-2">
            <Switch
              size="sm"
              :aria-label="__('Enabled')"
              :model-value="form.summary_enabled"
              @update:model-value="onEnabledChange"
            />
            <!-- on the label only: on the wrapper it would undo the switch's own toggle -->
            <span
              class="cursor-pointer text-sm-medium text-ink-gray-7"
              @click="onEnabledChange(!form.summary_enabled)"
            >
              {{ __("Enabled") }}
            </span>
          </div>
          <Button
            :label="__('Save')"
            theme="gray"
            variant="solid"
            :disabled="!isDirty"
            :loading="save.loading"
            @click="onSave"
          />
        </div>
      </template>
      <template #header-bottom>
        <TabList class="-mt-4">
          <TabTrigger value="settings" :label="__('Settings')" />
          <TabTrigger value="feedback" :label="__('Feedback')" />
        </TabList>
      </template>
      <template #content>
        <TabPanel value="settings">
          <div
            v-if="!form"
            class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
          >
            <ErrorMessage v-if="settings.error" :message="settings.error" />
            <LoadingIndicator v-else class="w-4" />
          </div>
          <div v-else class="flex flex-col gap-8">
            <section class="flex flex-col gap-4">
              <h2 class="text-md-semibold text-ink-gray-8">
                {{ __("When it runs") }}
              </h2>
              <div class="flex flex-col gap-1.5">
                <div class="flex flex-wrap items-center gap-2">
                  <Checkbox
                    v-model="form.autogenerate_summary"
                    :label="__('Summarize after every')"
                  />
                  <div class="flex items-center gap-2">
                    <TextInput
                      v-model="form.autogenerate_summary_after"
                      :disabled="!form.autogenerate_summary"
                      type="number"
                      min="1"
                      max="10"
                      step="1"
                      class="w-16"
                      :aria-label="__('Emails between summaries')"
                      @blur="form.autogenerate_summary_after = messageCount"
                    />
                    <span
                      class="text-base"
                      :class="
                        form.autogenerate_summary
                          ? 'text-ink-gray-8'
                          : 'text-ink-gray-5'
                      "
                    >
                      {{ __("emails") }}
                    </span>
                  </div>
                </div>
                <p class="ps-5.5 text-p-sm text-ink-gray-5">
                  {{
                    __(
                      "Customer and agent emails count. Internal comments are read but don't count."
                    )
                  }}
                </p>
              </div>
              <div class="flex flex-col gap-1.5">
                <Checkbox
                  v-model="form.summary_on_resolve"
                  :label="__('Update when resolved')"
                />
                <p
                  v-if="form.autogenerate_summary"
                  class="ps-5.5 text-p-sm text-ink-gray-5"
                >
                  {{
                    __(
                      "Skipped for tickets with fewer than {0} emails, unless they already have a summary.",
                      [messageCount]
                    )
                  }}
                </p>
                <p v-else class="ps-5.5 text-p-sm text-ink-gray-5">
                  {{
                    __(
                      "Runs for every resolved ticket, whatever its email count."
                    )
                  }}
                </p>
              </div>
              <!-- a description gives the banner layout, which wraps on narrow windows -->
              <Alert
                :title="__('Summaries by hand')"
                :description="
                  __(
                    'Agents can always use Generate summary in a ticket\'s ⋯ menu.'
                  )
                "
              />
            </section>
            <hr />
            <section
              class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2"
            >
              <div class="flex flex-col gap-1">
                <h2 class="text-md-semibold text-ink-gray-8">
                  {{ __("Model") }}
                </h2>
                <p class="text-p-sm text-ink-gray-6">
                  {{ __("A small, fast model is enough.") }}
                </p>
              </div>
              <Select
                v-model="form.model"
                :options="modelOptions"
                class="w-72 max-w-full"
                :aria-label="__('Model')"
              />
            </section>
            <hr />
            <section class="flex flex-col gap-3">
              <div class="flex flex-col gap-1">
                <h2 class="text-md-semibold text-ink-gray-8">
                  {{ __("Your instructions") }}
                </h2>
                <p class="text-p-sm text-ink-gray-6">
                  {{
                    __(
                      "Added on top of Helpdesk's defaults. Yours win where they differ."
                    )
                  }}
                </p>
              </div>
              <Textarea
                v-model="form.instructions"
                :rows="5"
                :aria-label="__('Your instructions')"
                :placeholder="
                  __('Example: Always mention the plan the customer is on.')
                "
              />
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-sm text-ink-gray-5">{{ __("Add:") }}</span>
                <Button
                  v-for="preset in presets"
                  :key="preset.label"
                  size="sm"
                  variant="outline"
                  :icon-left="
                    hasLine(preset.line) ? 'lucide-check' : 'lucide-plus'
                  "
                  :label="preset.label"
                  :title="preset.line"
                  :aria-pressed="hasLine(preset.line)"
                  @click="toggleLine(preset.line)"
                />
              </div>
              <p class="text-p-sm text-ink-gray-5">
                {{
                  __(
                    "The summary always starts with one short paragraph. Everything after it follows your instructions."
                  )
                }}
              </p>
            </section>
          </div>
        </TabPanel>
        <TabPanel value="feedback">
          <TicketSummaryFeedback @edit-instructions="tab = 'settings'" />
        </TabPanel>
        <ConfirmDialog
          v-if="confirm"
          :model-value="true"
          @update:model-value="confirm = null"
          :title="confirm.title"
          :message="confirm.message"
          :on-confirm="
            () => {
              confirm.onConfirm();
              confirm = null;
            }
          "
        />
      </template>
    </SettingsLayoutBase>
  </Tabs>
</template>

<script setup lang="ts">
import {
  Alert,
  Button,
  Checkbox,
  createListResource,
  createResource,
  ErrorMessage,
  LoadingIndicator,
  Select,
  Switch,
  TabList,
  TabPanel,
  Tabs,
  TabTrigger,
  Textarea,
  TextInput,
  toast,
} from "frappe-ui";
import { computed, onUnmounted, ref, watch } from "vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import { disableSettingModalOutsideClick } from "../settingsModal";
import TicketSummaryFeedback from "./TicketSummaryFeedback.vue";

type Form = {
  summary_enabled: boolean;
  autogenerate_summary: boolean;
  // TextInput gives a string; Number() on save
  autogenerate_summary_after: string;
  summary_on_resolve: boolean;
  model: string;
  instructions: string;
};

const emit = defineEmits<{ back: [] }>();

const tab = ref("settings");
const form = ref<Form | null>(null);
const savedForm = ref("");
const confirm = ref<{
  title: string;
  message: string;
  onConfirm: () => void;
} | null>(null);

const presets = [
  {
    label: __("Bullet points"),
    line: __("Write the story as short bullet points."),
  },
  {
    label: __("Keep it short"),
    line: __("Keep the whole summary under 60 words."),
  },
  {
    label: __("Mention IDs"),
    line: __("Always include order, invoice or account numbers."),
  },
  {
    label: __("Customer's mood"),
    line: __("Say if the customer is upset or has been waiting long."),
  },
];

function load(data) {
  form.value = {
    summary_enabled: Boolean(data.summary_enabled),
    autogenerate_summary: Boolean(data.autogenerate_summary),
    autogenerate_summary_after: String(data.autogenerate_summary_after ?? ""),
    summary_on_resolve: Boolean(data.summary_on_resolve),
    model: data.model || "",
    instructions: data.instructions || "",
  };
  savedForm.value = JSON.stringify(form.value);
}

const settings = createResource({
  url: "helpdesk.ai.summary.api.get_summary_settings",
  method: "GET",
  auto: true,
  onSuccess: load,
});

const save = createResource({
  url: "helpdesk.ai.summary.api.save_summary_settings",
  onSuccess(data) {
    load(data);
    toast.success(__("Ticket summary settings saved"));
  },
  onError: (error) => toast.error(error.messages?.[0] || error.message),
});

const models = createListResource({
  doctype: "Flow Model",
  fields: ["name", "title"],
  filters: { enabled: 1, embedding: 0 },
  orderBy: "title asc",
  pageLength: 999,
  auto: true,
});

const defaultModel = createResource({
  url: "frappe.client.get_single_value",
  params: { doctype: "Flow Settings", field: "default_model" },
  auto: true,
});

const modelOptions = computed(() => {
  const list = models.data ?? [];
  const title = (name: string) =>
    list.find((m) => m.name === name)?.title || name;
  const options = [
    {
      // Flow runs an agent without a model on the site's default model
      label: defaultModel.data
        ? __("Site default ({0})", [title(defaultModel.data)])
        : __("Site default"),
      value: "",
    },
    ...list.map((m) => ({ label: m.title || m.name, value: m.name })),
  ];
  // a disabled model the agent still points at stays selectable
  const current = form.value?.model;
  if (current && !list.some((m) => m.name === current))
    options.push({ label: __("{0} (disabled)", [current]), value: current });
  return options;
});

const isDirty = computed(
  () => Boolean(form.value) && JSON.stringify(form.value) !== savedForm.value
);
watch(isDirty, (dirty) => (disableSettingModalOutsideClick.value = dirty));
onUnmounted(() => (disableSettingModalOutsideClick.value = false));

// min and max on the input only guide the spinner; a typed value can be outside 1 to 10
const messageCount = computed(() =>
  Math.min(
    10,
    Math.max(1, Math.round(Number(form.value?.autogenerate_summary_after)) || 1)
  )
);

function onEnabledChange(on: boolean) {
  if (on) {
    form.value!.summary_enabled = true;
    return;
  }
  confirm.value = {
    title: __("Turn off {0}", [__("Ticket summary")]),
    message: __(
      "Agents stop seeing summaries, and no new ones are made. Saved summaries are kept."
    ),
    onConfirm: () => (form.value!.summary_enabled = false),
  };
}

function onSave() {
  const f = form.value!;
  save.submit({
    ...f,
    autogenerate_summary_after: messageCount.value,
    model: f.model || null,
  });
}

function goBack() {
  if (!isDirty.value) return emit("back");
  confirm.value = {
    title: __("Unsaved changes"),
    message: __(
      "Are you sure you want to go back? Unsaved changes will be lost."
    ),
    onConfirm: () => emit("back"),
  };
}

function lines() {
  return (form.value?.instructions ?? "").split("\n");
}

function hasLine(line: string) {
  return lines().some((l) => l.trim() === line);
}

function toggleLine(line: string) {
  const f = form.value!;
  if (hasLine(line)) {
    f.instructions = lines()
      .filter((l) => l.trim() !== line)
      .join("\n");
    return;
  }
  const text = f.instructions.trimEnd();
  f.instructions = text ? `${text}\n${line}` : line;
}
</script>
