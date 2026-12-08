<template>
  <div
    ref="scroller"
    class="activity-timeline min-h-0 flex-1 overflow-y-auto"
    data-testid="whatsapp-thread"
  >
    <div
      v-if="isEmpty"
      class="flex h-full flex-col items-center justify-center gap-2 text-ink-gray-4"
    >
      <WhatsAppIcon class="size-6" />
      <p class="text-p-base text-ink-gray-5">
        {{ __("No {0} yet", [__("WhatsApp messages")]) }}
      </p>
    </div>
    <div
      v-else
      ref="content"
      class="px-3 pb-[calc(1rem+var(--composer-reserve,0px))] pt-4 sm:px-5"
    >
      <MessageList
        :messages="whatsapp.messages.messages"
        :loading="whatsapp.messages.loading"
        :error="whatsapp.messages.error"
        :can-reply="whatsapp.canReply"
        :sender-name="whatsapp.contactName || __('Contact')"
        :you-label="__('You')"
        :reacted-by-label="__('Reacted by')"
        :reply-label="__('Reply')"
        :replying-to-label="__('Replying to')"
        :react-label="__('React')"
        :failed-message-label="__('Failed to send message')"
        :error-label="__('Could not load the WhatsApp conversation')"
        :today-label="__('Today')"
        :yesterday-label="__('Yesterday')"
        @reply="emit('reply', $event)"
        @react="
          ({ messageName, emoji }) =>
            whatsapp.messages.react(messageName, emoji)
        "
      >
        <template #actions="{ message }">
          <Button
            v-if="mentionedTicket(message)"
            variant="ghost"
            size="xs"
            :tooltip="__('Open ticket #{0}', [mentionedTicket(message)])"
            :aria-label="__('Open ticket #{0}', [mentionedTicket(message)])"
            :route="{
              name: 'TicketAgent',
              params: { ticketId: mentionedTicket(message) },
            }"
          >
            <template #icon>
              <LucideArrowUpRight class="size-4 text-ink-gray-7" />
            </template>
          </Button>
        </template>
      </MessageList>
      <div
        v-if="whatsapp.messages.error && !whatsapp.messages.messages.length"
        class="mt-3 flex justify-center"
      >
        <Button :label="__('Retry')" @click="whatsapp.messages.reload()" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useResizeObserver } from "@vueuse/core";
import { MessageList, type WhatsAppMessage } from "@whatsapp/ui";
import { Button } from "frappe-ui";
import LucideArrowUpRight from "~icons/lucide/arrow-up-right";
import { computed, nextTick, onMounted, useTemplateRef, watch } from "vue";
import type { TicketWhatsApp } from "./useTicketWhatsApp";
import WhatsAppIcon from "./WhatsAppIcon.vue";

const props = defineProps<{ whatsapp: TicketWhatsApp }>();
const emit = defineEmits<{ reply: [message: WhatsAppMessage] }>();

const scroller = useTemplateRef<HTMLElement>("scroller");
const content = useTemplateRef<HTMLElement>("content");
let previous = { scrollHeight: 0, clientHeight: 0 };

const isEmpty = computed(() => {
  const { loading, error, messages } = props.whatsapp.messages;
  return !loading && !error && !messages.length;
});

// stay on the latest message while the thread shrinks or the room under it for the composer grows
useResizeObserver([scroller, content], keepPinned, { box: "border-box" });

// judged on the pre-resize sizes, so our own scrolls never unpin; 0 means just shown
function keepPinned() {
  const element = scroller.value;
  if (!element) return;
  const gap = previous.scrollHeight - element.scrollTop - previous.clientHeight;
  if (!previous.clientHeight || gap < 8)
    element.scrollTop = element.scrollHeight;
  previous = {
    scrollHeight: element.scrollHeight,
    clientHeight: element.clientHeight,
  };
}

// our own messages naming a later ticket, like the new-ticket notice on a closed one; names can be any naming series
function mentionedTicket(message: WhatsAppMessage): string | undefined {
  const text = message.message;
  if (message.direction !== "Outgoing" || !text) return;
  return props.whatsapp.conversation?.later_tickets.find((ticket) =>
    namesTicket(text, ticket)
  );
}

// a whole name, so ticket 12 doesn't match inside IS-0112
function namesTicket(text: string, ticket: string): boolean {
  const name = ticket.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const edge = "[\\p{L}\\p{N}_-]";
  return new RegExp(`(?<!${edge})${name}(?!${edge})`, "u").test(text);
}

function scrollToLatest() {
  nextTick(() => {
    if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight;
  });
}

watch(() => props.whatsapp.messages.messages.length, scrollToLatest);

onMounted(scrollToLatest);
</script>

<style scoped>
/* reaches into @whatsapp/ui's bubble markup; drop once the package reveals actions on touch itself */
@media (hover: none) {
  :deep([data-direction] > div > .opacity-0) {
    opacity: 1;
    pointer-events: auto;
  }
}
</style>
