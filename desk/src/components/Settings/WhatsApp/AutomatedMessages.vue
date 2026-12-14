<template>
  <div v-if="defaults.data" class="flex flex-col">
    <div
      v-for="row in rows"
      :key="row.name"
      :data-name="row.name"
      class="grid gap-3 border-b border-outline-gray-2 py-4 last:border-0 md:grid-cols-[200px_1fr] md:gap-4"
    >
      <div class="flex flex-col gap-1">
        <span class="text-base font-medium text-ink-gray-8">
          {{ row.message }}
        </span>
        <span class="text-p-sm text-ink-gray-5">{{ row.description }}</span>
      </div>
      <div class="flex flex-col gap-1.5">
        <component
          :is="row.maxLength ? TextInput : Textarea"
          :model-value="row.text"
          :rows="3"
          :maxlength="row.maxLength"
          :aria-label="row.message"
          :disabled="!canWrite"
          @update:model-value="(text: string) => setText(row.name, text)"
        />
        <div class="flex items-start gap-2">
          <span class="flex-1 text-p-xs text-ink-gray-5">{{ row.hint }}</span>
          <Button
            :label="__('Reset')"
            :disabled="!canWrite || !row.changed"
            @click="setText(row.name, null)"
          />
        </div>
      </div>
    </div>
    <ErrorMessage :message="settings.error" />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import type { WhatsAppSettingsController } from "@whatsapp/ui";
import {
  Button,
  createResource,
  ErrorMessage,
  Textarea,
  TextInput,
} from "frappe-ui";
import { computed } from "vue";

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
    description: __("A tap creates a new ticket."),
    hint: __("Max {0} characters.", [BUTTON_LENGTH]),
    maxLength: BUTTON_LENGTH,
  },
  {
    name: "helpdesk_no_ticket_button",
    message: __("Button: no"),
    description: __("A tap creates no ticket."),
    hint: __("Max {0} characters.", [BUTTON_LENGTH]),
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

const defaults = createResource({
  url: "helpdesk.integrations.whatsapp.api.get_message_defaults",
  auto: true,
});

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

function setText(fieldname: string, text: string | null) {
  props.settings.doc[fieldname] =
    text === defaults.data[fieldname] ? null : text;
}
</script>
