<template>
  <div ref="root" class="feedback grid">
    <section
      class="feedback-form col-start-1 row-start-1 px-4 pb-6 pt-5 sm:px-6"
      :class="{ 'is-leaving': sent }"
      :inert="sent"
      :aria-hidden="sent"
    >
      <header class="mb-5 flex items-start justify-between gap-2">
        <div class="flex flex-col gap-1.5">
          <h3 class="text-2xl-semibold leading-6 text-ink-gray-8">
            {{ __("What would help you decide?") }}
          </h3>
          <p class="text-p-base text-ink-gray-6">
            {{ __("Pick anything that applies before your trial ends.") }}
          </p>
        </div>
        <Button
          variant="ghost"
          icon="lucide-x"
          :aria-label="__('Close')"
          @click="emit('close')"
        />
      </header>

      <div class="flex flex-col gap-4">
        <ul
          class="flex flex-col divide-y divide-outline-gray-1 overflow-hidden rounded-5 border border-outline-gray-2"
        >
          <li
            v-for="(reason, i) in REASONS"
            :key="reason.value"
            class="reason"
            :style="{ '--i': i }"
          >
            <label
              class="reason-row flex cursor-pointer items-center gap-2.5 px-3 py-2 text-sm transition-colors duration-150"
              :class="
                picked.includes(reason.value)
                  ? 'text-ink-gray-9'
                  : 'text-ink-gray-6 hover:text-ink-gray-9'
              "
            >
              <Checkbox
                class="reason-check"
                :class="{ 'is-on': picked.includes(reason.value) }"
                :model-value="picked.includes(reason.value)"
                @update:model-value="toggle(reason.value)"
              />
              <span class="flex-1">{{ reason.label }}</span>
            </label>
          </li>
        </ul>

        <Textarea
          v-model="note"
          :rows="3"
          :placeholder="__('Anything else? (optional)')"
        />

        <div class="flex flex-col">
          <Checkbox
            v-model="contact"
            :label="__('Have someone from Frappe contact us about plans')"
          />
          <div class="expand" :class="{ 'is-open': contact }">
            <p class="overflow-hidden ps-6 text-p-sm text-ink-gray-5">
              <span class="block pt-1.5">
                {{
                  __("We will reach out to your Frappe Cloud account email.")
                }}
              </span>
            </p>
          </div>
        </div>
      </div>

      <footer class="mt-6 flex justify-end">
        <Button
          class="send"
          variant="solid"
          :label="sendLabel"
          :disabled="!canSend"
          :loading="sending"
          @click="send"
        />
      </footer>
    </section>

    <TrialFeedbackThanks
      v-if="sent"
      class="col-start-1 row-start-1"
      :reasons="pickedReasons.map((reason) => reason.label)"
      :is-contact-requested="contact"
      @close="emit('close')"
    />
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { isMac } from "@helpdesk/shared/utils";
import { useEventListener } from "@vueuse/core";
import { Button, Checkbox, Textarea, toast } from "frappe-ui";
import { computed, nextTick, ref, useTemplateRef } from "vue";
import TrialFeedbackThanks from "./TrialFeedbackThanks.vue";

export interface TrialFeedback {
  reasons: string[];
  note: string;
  contact_requested: boolean;
}

// `value` is what is sent, in English whatever the display language
const REASONS = [
  {
    value: "My support emails are not turning into tickets",
    label: __("My support emails are not turning into tickets"),
  },
  {
    value: "SLAs or assignment rules do not fit how my team works",
    label: __("SLAs or assignment rules do not fit how my team works"),
  },
  {
    value: "I do not get notified about new tickets and replies",
    label: __("I do not get notified about new tickets and replies"),
  },
  {
    value: "I cannot control what each agent can see or do",
    label: __("I cannot control what each agent can see or do"),
  },
  {
    value: "Reports do not show what I need",
    label: __("Reports do not show what I need"),
  },
];

const sendLabel = isMac
  ? __("Send feedback (⌘ + ⏎)")
  : __("Send feedback (Ctrl + ⏎)");

const props = defineProps<{
  submit: (feedback: TrialFeedback) => Promise<void>;
}>();
const emit = defineEmits<{ close: [] }>();

const picked = ref<string[]>([]);
const note = ref("");
const contact = ref(false);
const sending = ref(false);
const sent = ref(false);
const root = useTemplateRef<HTMLElement>("root");

const pickedReasons = computed(() =>
  REASONS.filter((reason) => picked.value.includes(reason.value))
);

const canSend = computed(
  () => picked.value.length > 0 || Boolean(note.value.trim()) || contact.value
);

useEventListener(window, "keydown", onKey);

function onKey(event: KeyboardEvent) {
  const isModified = event.metaKey || event.ctrlKey;
  if (!isModified || event.key !== "Enter") return;
  event.preventDefault();
  send();
}

async function send() {
  if (!canSend.value || sending.value || sent.value) return;
  sending.value = true;
  try {
    await props.submit({
      reasons: picked.value,
      note: note.value.trim(),
      contact_requested: contact.value,
    });
    await showThanks();
  } catch (error) {
    toast.error(
      error?.messages?.[0] ||
        __("Could not send your feedback. Please try again.")
    );
  } finally {
    sending.value = false;
  }
}

async function showThanks() {
  if (!root.value) return;
  const from = root.value.offsetHeight;
  sent.value = true;
  await nextTick();
  morphHeight(root.value, from);
}

// The dialog eases from the form's height down to the thank-you screen's
function morphHeight(element: HTMLElement, from: number) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  element.animate(
    [{ height: `${from}px` }, { height: `${element.offsetHeight}px` }],
    { duration: 320, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" }
  );
}

function toggle(value: string) {
  picked.value = picked.value.includes(value)
    ? picked.value.filter((reason) => reason !== value)
    : [...picked.value, value];
}
</script>

<style scoped>
.reason {
  animation: rise 260ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
  animation-delay: calc(var(--i) * 35ms + 60ms);
}
.reason-row:active {
  transform: scale(0.985);
}
.reason-row {
  transition: color 150ms ease, transform 120ms ease;
}
.reason-check.is-on :deep(input) {
  animation: pop 260ms cubic-bezier(0.3, 1.6, 0.5, 1);
}

.expand {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  transition: grid-template-rows 180ms ease, opacity 180ms ease;
}
.expand.is-open {
  grid-template-rows: 1fr;
  opacity: 1;
}

.send:not(:disabled):active {
  transform: scale(0.96);
}
.send {
  transition: transform 120ms ease;
}

.feedback-form {
  transition: opacity 200ms ease, transform 240ms ease, filter 240ms ease;
}
.feedback-form.is-leaving {
  position: absolute;
  inset: 0 0 auto 0;
  opacity: 0;
  transform: scale(0.97);
  filter: blur(4px);
  visibility: hidden;
  transition: opacity 200ms ease, transform 240ms ease, filter 240ms ease,
    visibility 0s 240ms;
}

.feedback {
  position: relative;
  overflow: clip;
}

@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
@keyframes pop {
  50% {
    transform: scale(1.18);
  }
}

@media (prefers-reduced-motion: reduce) {
  .reason,
  .reason-check.is-on :deep(input) {
    animation: none;
  }
  .feedback-form,
  .feedback-form.is-leaving,
  .expand,
  .reason-row,
  .send {
    transition: none;
    filter: none;
    transform: none;
  }
}
</style>
