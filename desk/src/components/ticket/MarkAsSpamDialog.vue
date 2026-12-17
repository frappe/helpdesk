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
          @click="markAsSpam(false)"
        />
        <Button
          variant="solid"
          theme="red"
          icon-left="lucide-ban"
          :label="__('Mark as spam and block sender')"
          @click="markAsSpam(true)"
        />
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button, createResource, Dialog, toast } from "frappe-ui";
import { useRouter } from "vue-router";

const UNDO_WINDOW = 5000;

const props = defineProps<{ ticket: string; sender: string }>();
const open = defineModel<boolean>({ default: false });
const router = useRouter();

const spam = createResource({
  url: "helpdesk.api.suspended_email.mark_ticket_as_spam",
  onError(error: any) {
    toast.error(
      error?.messages?.[0] || __("Failed to mark the ticket as spam.")
    );
  },
});

/** Marking deletes the ticket, so it waits: Undo has only to cancel it. */
function markAsSpam(blockSender: boolean) {
  const { ticket } = props;
  const params = { ticket, block_sender: blockSender };
  const timer = setTimeout(() => {
    toast.dismiss(toastId);
    spam.submit(params);
  }, UNDO_WINDOW);

  const toastId = toast.success(
    blockSender
      ? __("Marked as spam and sender blocked")
      : __("Marked as spam"),
    {
      // the timer closes it
      duration: Infinity,
      classes: { cancelButton: "ms-auto shrink-0", actionButton: "!ms-0" },
      // the toast's second button
      cancel: {
        label: __("View"),
        onClick() {
          clearTimeout(timer);
          spam.submit(params, { onSuccess: openSuspendedEmail });
        },
      },
      action: {
        label: __("Undo"),
        onClick() {
          clearTimeout(timer);
          router.push({ name: "TicketAgent", params: { ticketId: ticket } });
        },
      },
    }
  );
  open.value = false;
  router.push({ name: "TicketsAgent" });
}

function openSuspendedEmail([email]: string[]) {
  router.push({ name: "SuspendedEmails", query: { email } });
}
</script>
