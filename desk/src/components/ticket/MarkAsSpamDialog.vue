<template>
  <!-- asks like Delete category: each answer is its own button, the red one last -->
  <Dialog
    v-model:open="open"
    :title="__('Mark ticket #{0} as spam?', [ticket])"
  >
    <template #default>
      <div class="flex flex-col gap-3">
        <p class="text-p-base text-ink-gray-7">
          {{
            __(
              "This ticket will be deleted. Its emails will move to Suspended emails, where you can recover them."
            )
          }}
        </p>
        <p class="text-p-base text-ink-gray-7 [overflow-wrap:anywhere]">
          {{
            __(
              "On blocking the sender {0}, all future emails from the address will go to Suspended emails.",
              [sender]
            )
          }}
        </p>
      </div>
    </template>
    <template #actions>
      <div class="flex w-full flex-col gap-2">
        <Button
          variant="subtle"
          icon-left="lucide-mail-warning"
          :label="__('Mark as spam')"
          :disabled="spam.loading"
          :loading="spam.loading && !blockSender"
          @click="markAsSpam(false)"
        />
        <Button
          variant="solid"
          theme="red"
          icon-left="lucide-ban"
          :label="__('Mark as spam and block sender')"
          :disabled="spam.loading"
          :loading="spam.loading && blockSender"
          @click="markAsSpam(true)"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, createResource, Dialog, toast } from "frappe-ui";
import { ref } from "vue";
import { useRouter } from "vue-router";

const props = defineProps<{ ticket: string; sender: string }>();
const open = defineModel<boolean>({ default: false });
const router = useRouter();

// the button pressed, so only it spins
const blockSender = ref(false);

const spam = createResource({
  url: "helpdesk.api.suspended_email.mark_ticket_as_spam",
  makeParams: () => ({
    ticket: props.ticket,
    block_sender: blockSender.value,
  }),
  onSuccess({ emails, can_undo }: { emails: string[]; can_undo: boolean }) {
    open.value = false;
    const blockedSender = blockSender.value ? props.sender : null;
    toast.success(
      blockedSender
        ? __("Marked as spam and sender blocked")
        : __("Marked as spam"),
      {
        duration: 10000,
        classes: { cancelButton: "ms-auto shrink-0", actionButton: "!ms-0" },
        // the toast's second button
        cancel: {
          label: __("View"),
          onClick: () =>
            router.push({
              name: "SuspendedEmails",
              query: { email: emails[0] },
            }),
        },
        action: can_undo
          ? {
              label: __("Undo"),
              onClick: () =>
                undo.submit({ emails, blocked_sender: blockedSender }),
            }
          : undefined,
      }
    );
    router.push({ name: "TicketsAgent" });
  },
  // the dialog stays open, so the agent can read why and close it
  onError(error: any) {
    toast.error(
      error?.messages?.[0] || __("Failed to mark the ticket as spam.")
    );
  },
});

const undo = createResource({
  url: "helpdesk.api.suspended_email.undo_mark_as_spam",
  onSuccess(ticket: string) {
    toast.success(__("Emails recovered as ticket #{0}", [ticket]));
    router.push({ name: "TicketAgent", params: { ticketId: ticket } });
  },
  onError(error: any) {
    toast.error(error?.messages?.[0] || __("Failed to recover the emails."));
  },
});

function markAsSpam(block: boolean) {
  blockSender.value = block;
  spam.submit();
}
</script>
