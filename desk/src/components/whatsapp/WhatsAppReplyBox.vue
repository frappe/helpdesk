<template>
  <div data-testid="whatsapp-composer">
    <!-- wait for the conversation, so the box does not flash before the window state is known -->
    <template v-if="whatsapp.conversation">
      <div v-if="whatsapp.conversation.has_follow_up" class="px-6 py-3 md:px-5">
        <div
          role="status"
          class="flex items-center gap-2 rounded-6 bg-surface-gray-2 px-3 py-2 text-sm text-ink-gray-7"
          data-testid="whatsapp-follow-up"
        >
          <span
            class="lucide-info size-4 shrink-0 text-ink-gray-5"
            aria-hidden="true"
          />
          <span class="min-w-0 flex-1">
            {{ followUpText(whatsapp.conversation.follow_up_ticket) }}
          </span>
          <Button
            v-if="whatsapp.conversation.follow_up_ticket"
            class="shrink-0"
            size="sm"
            variant="solid"
            :label="__('Open ticket')"
            icon-right="lucide-arrow-up-right"
            :route="{
              name: 'TicketAgent',
              params: { ticketId: whatsapp.conversation.follow_up_ticket },
            }"
          />
        </div>
      </div>
      <p
        v-else-if="!whatsapp.conversation.to"
        class="flex items-center gap-2 px-6 py-4 text-p-base text-ink-gray-7 md:px-5"
        data-testid="whatsapp-no-recipient"
      >
        <span
          class="lucide-info size-4 shrink-0 text-ink-gray-5"
          aria-hidden="true"
        />
        {{ __("This contact has not messaged on WhatsApp yet") }}
      </p>
      <div v-else-if="!whatsapp.windowOpen" class="px-6 py-3 md:px-5">
        <div
          role="status"
          class="flex items-center gap-2 rounded-6 bg-surface-gray-2 px-3 py-2 text-sm text-ink-gray-7"
          data-testid="whatsapp-template-only"
        >
          <span
            class="lucide-info size-4 shrink-0 text-ink-amber-5"
            aria-hidden="true"
          />
          <span class="min-w-0 flex-1">
            {{
              __(
                "The 24-hour reply window has closed. Send an approved template to restart the conversation."
              )
            }}
          </span>
          <Button
            class="shrink-0"
            size="sm"
            variant="solid"
            :label="__('Send Template')"
            @click="showTemplates = true"
          />
        </div>
      </div>
      <div v-else class="flex flex-col gap-2 px-6 py-3 md:px-5">
        <SavedReplyActions
          ref="savedReplyActions"
          :ticket-id="whatsapp.ticketName"
          doctype="HD Ticket"
        />
        <MessageInput
          ref="input"
          v-bind="whatsapp.messages"
          :sender-name="whatsapp.contactName || __('Contact')"
          :placeholder="__('Type a message')"
          :you-label="__('You')"
          :upload-document-label="__('Upload Document')"
          :upload-image-label="__('Upload Image')"
          :upload-video-label="__('Upload Video')"
          :caption-placeholder="__('Add a caption...')"
          :send-label="__('Send')"
          :replying-to-label="__('Replying to')"
          :dismiss-reply-label="__('Dismiss reply')"
          window-closed-label=""
          window-unopened-label=""
          @send="onSent"
        >
          <template #leading-actions>
            <Button
              variant="ghost"
              :tooltip="__('Saved replies')"
              :aria-label="__('Saved replies')"
              icon="lucide-zap"
              @click="showSavedReplies = true"
            />
            <Button
              variant="ghost"
              :tooltip="__('Templates')"
              :aria-label="__('Templates')"
              :icon="WhatsAppIcon"
              @click="showTemplates = true"
            />
          </template>
        </MessageInput>
      </div>
    </template>
    <WhatsAppTemplatePicker
      v-if="whatsapp.enabled"
      v-model="showTemplates"
      :ticket="whatsapp.ticketName"
      :to="whatsapp.conversation?.to"
      :allowed="whatsapp.conversation?.templates ?? []"
      @sent="onTemplateSent"
    />
    <SavedRepliesSelectorModal
      v-model="showSavedReplies"
      doctype="HD Ticket"
      :ticket-id="whatsapp.ticketName"
      @apply="applySavedReply"
    />
  </div>
</template>

<script setup lang="ts">
import SavedRepliesSelectorModal from "@/components/SavedRepliesSelectorModal.vue";
import SavedReplyActions from "@/components/SavedReplyActions/SavedReplyActions.vue";
import { replyComposer } from "@/pages/ticket/modalStates";
import { __ } from "@/translation";
import type { RenderedSavedReply } from "@/types";
import { getErrorMessage } from "@helpdesk/shared/utils";
import { MessageInput } from "@whatsapp/ui";
import { Button, call } from "frappe-ui";
import { onBeforeUnmount, ref, useTemplateRef, watch } from "vue";
import type { TicketWhatsApp } from "./useTicketWhatsApp";
import WhatsAppIcon from "./WhatsAppIcon.vue";
import WhatsAppTemplatePicker from "./WhatsAppTemplatePicker.vue";

const props = defineProps<{ whatsapp: TicketWhatsApp }>();
const emit = defineEmits<{ sent: [] }>();

const input = useTemplateRef<{ focus: () => void }>("input");
const savedReplyActions =
  useTemplateRef<InstanceType<typeof SavedReplyActions>>("savedReplyActions");
const showTemplates = ref(false);
const showSavedReplies = ref(false);

// the name is left out when the agent can't read the newer ticket
function followUpText(ticket: string | null): string {
  return ticket
    ? __("The customer opened ticket #{0}. Reply there.", [ticket])
    : __("The customer opened a newer ticket.");
}

function onSent() {
  savedReplyActions.value?.submit();
  emit("sent");
}

// the two controllers are independent, so a template send refreshes the thread itself
function onTemplateSent() {
  props.whatsapp.messages.reload();
  emit("sent");
}

/** Insert a saved reply as WhatsApp text and stage its actions for the send. */
async function applySavedReply(reply: RenderedSavedReply) {
  const ticket = props.whatsapp.ticketName;
  const text = reply.name && (await renderSavedReply(reply.name));
  // a ticket switch while it renders resets the draft, so the reply must not land in the next one
  if (!text || ticket !== props.whatsapp.ticketName) return;
  const draft = props.whatsapp.messages.draft;
  props.whatsapp.messages.setDraft(draft ? `${draft}\n${text}` : text);
  savedReplyActions.value?.add(reply);
  focus();
}

function renderSavedReply(savedReply: string): Promise<string | null> {
  return call("helpdesk.integrations.whatsapp.api.render_saved_reply", {
    ticket: props.whatsapp.ticketName,
    saved_reply: savedReply,
  }).catch((error: unknown) => {
    getErrorMessage(error, true, __("Could not insert the saved reply"));
    return null;
  });
}

function focus() {
  input.value?.focus();
}

// the WhatsApp draft does not survive a reload, so the actions staged with it go too
watch(savedReplyActions, (actions) => {
  if (actions && !props.whatsapp.messages.draft) actions.clear();
});

// the command palette inserts here only while the text box shows
watch(
  savedReplyActions,
  (actions) => {
    if (actions) replyComposer.value = applySavedReply;
    else if (replyComposer.value === applySavedReply)
      replyComposer.value = null;
  },
  { immediate: true }
);

onBeforeUnmount(() => {
  if (replyComposer.value === applySavedReply) replyComposer.value = null;
});

defineExpose({ focus });
</script>
