<template>
  <div class="flex flex-col gap-2">
    <Grid
      v-if="defaults.data"
      :model-value="rows"
      :columns="columns"
      :disabled="!canWrite"
      :cell-error="cellError"
      cannot-add-rows
      cannot-delete-rows
      @edit="({ row }) => (editing = row.name)"
    >
      <template #cell="{ row, column }">
        <Tooltip
          v-if="column.fieldname === 'text'"
          :text="row.hint"
          :disabled="!row.hint"
        >
          <TextInput
            :model-value="row.text"
            :aria-label="row.message"
            @update:model-value="(text: string) => setText(row.name, text)"
          />
        </Tooltip>
        <div
          v-else-if="column.fieldname === 'reset'"
          class="flex items-center px-2"
        >
          <Button
            :label="__('Reset')"
            :disabled="!row.changed"
            @click="setText(row.name, null)"
          />
        </div>
        <div v-else class="flex flex-col gap-1 px-2 py-2 text-sm">
          <span class="text-ink-gray-8">{{ row.message }}</span>
          <span class="text-ink-gray-5">{{ row.description }}</span>
        </div>
      </template>
    </Grid>
    <ErrorMessage :message="settings.error" />
    <Dialog v-model:open="editorOpen" :title="editingRow?.message">
      <FormControl
        v-if="editingRow"
        type="textarea"
        :rows="5"
        :model-value="editingRow.text"
        :description="editingRow.hint"
        :disabled="!canWrite"
        @update:model-value="(text: string) => setText(editingRow.name, text)"
      />
    </Dialog>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Grid } from "@framework/ui";
import type { WhatsAppSettingsController } from "@whatsapp/ui";
import {
  Button,
  createResource,
  Dialog,
  ErrorMessage,
  FormControl,
  TextInput,
  Tooltip,
} from "frappe-ui";
import { computed, ref } from "vue";

const props = defineProps<{
  settings: WhatsAppSettingsController;
  canWrite: boolean;
}>();

// Meta caps button titles at 20 characters
const BUTTON_LENGTH = 20;
const MESSAGES = [
  {
    name: "helpdesk_closed_ticket_prompt",
    message: __("Closed ticket prompt"),
    description: __(
      "Sent when a customer writes after their last ticket is closed. Has the 2 buttons below."
    ),
    hint: __(
      "{0} becomes the number of the customer's closed ticket, for example #0003.",
      ["{{ closed_ticket }}"]
    ),
  },
  {
    name: "helpdesk_new_ticket_button",
    message: __("Button: yes"),
    description: __("A tap creates a new ticket. Max {0} characters.", [
      BUTTON_LENGTH,
    ]),
    maxLength: BUTTON_LENGTH,
  },
  {
    name: "helpdesk_no_ticket_button",
    message: __("Button: no"),
    description: __("A tap creates no ticket. Max {0} characters.", [
      BUTTON_LENGTH,
    ]),
    maxLength: BUTTON_LENGTH,
  },
  {
    name: "helpdesk_no_ticket_reply",
    message: __("No reply"),
    description: __("Sent after the customer taps the no button."),
  },
  {
    name: "helpdesk_new_ticket_reply",
    message: __("Yes reply"),
    description: __("Sent after the customer taps the yes button."),
    hint: __("{0} becomes the number of the new ticket, for example #0042.", [
      "{{ new_ticket }}",
    ]),
  },
];
const columns = [
  { fieldname: "message", label: __("Message"), width: 230 },
  { fieldname: "text", label: __("Text sent") },
  { fieldname: "reset", label: "", width: 84 },
];

const defaults = createResource({
  url: "helpdesk.integrations.whatsapp.messages.get_defaults",
  auto: true,
});
const editing = ref("");

// an empty field sends the default, so the default is never stored
const rows = computed(() =>
  MESSAGES.map((message) => {
    const stored = props.settings.doc[message.name] as string | null;
    return {
      ...message,
      text: stored ?? defaults.data?.[message.name] ?? "",
      changed: stored != null,
    };
  })
);
const editingRow = computed(() =>
  rows.value.find((row) => row.name === editing.value)
);
const editorOpen = computed({
  get: () => Boolean(editingRow.value),
  set: (open: boolean) => !open && (editing.value = ""),
});

function setText(fieldname: string, text: string | null) {
  props.settings.doc[fieldname] =
    text === defaults.data[fieldname] ? null : text;
}

function cellError(row: Record<string, any>, column: { fieldname: string }) {
  if (column.fieldname !== "text" || !row.maxLength) return;
  if (row.text.length > row.maxLength)
    return __("Max {0} characters", [row.maxLength]);
}
</script>
