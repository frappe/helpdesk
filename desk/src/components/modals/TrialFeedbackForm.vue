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
              <span class="text-xs tabular-nums text-ink-gray-4">
                {{ i + 1 }}
              </span>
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

      <footer class="mt-6 flex items-center justify-between gap-2">
        <span class="flex items-center gap-1.5 text-xs text-ink-gray-4">
          <KeyboardShortcut combo="Mod+Enter" bg />
          {{ __("to send") }}
        </span>
        <Button
          class="send"
          variant="solid"
          :label="__('Send feedback')"
          :disabled="!canSend"
          @click="send"
        />
      </footer>
    </section>

    <section
      v-if="sent"
      class="feedback-done col-start-1 row-start-1 flex flex-col items-center justify-center gap-5 px-6 py-8 text-center"
      role="status"
      @mouseenter="paused = true"
      @mouseleave="paused = false"
    >
      <div class="relative grid size-14 place-items-center">
        <span class="ring absolute inset-0 rounded-full" />
        <span
          v-for="n in 10"
          :key="n"
          class="spark absolute left-1/2 top-1/2 size-1 rounded-full bg-surface-gray-7"
          :style="{ '--a': `${n * 36}deg` }"
        />
        <svg viewBox="0 0 56 56" class="relative size-14" aria-hidden="true">
          <circle class="check-circle" cx="28" cy="28" r="26" pathLength="1" />
          <path
            class="check-mark"
            d="M18 28.5l6.5 6.5L38 21.5"
            pathLength="1"
          />
        </svg>
      </div>

      <div class="rise flex flex-col gap-1.5" style="--d: 0">
        <h3 class="text-2xl-semibold text-ink-gray-9">
          {{ __("Thanks, that helps") }}
        </h3>
        <p class="text-p-base text-ink-gray-6">
          {{
            contact
              ? __("Someone from Frappe will reach out about plans.")
              : __("The Helpdesk team reads every note.")
          }}
        </p>
      </div>

      <div
        v-if="picked.length"
        class="flex max-w-sm flex-wrap justify-center gap-1.5"
      >
        <Badge
          v-for="(reason, i) in pickedReasons"
          :key="reason.value"
          class="rise"
          :style="{ '--d': i + 1 }"
          theme="gray"
          size="md"
          :label="reason.label"
        />
      </div>

      <Button
        class="rise"
        :style="{ '--d': picked.length + 1 }"
        :label="__('Done')"
        @click="emit('close')"
      />

      <span
        class="countdown"
        :class="{ 'is-paused': paused }"
        @animationend="emit('close')"
      />
    </section>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useEventListener } from "@vueuse/core";
import { Badge, Button, Checkbox, KeyboardShortcut, Textarea } from "frappe-ui";
import { computed, nextTick, ref, useTemplateRef } from "vue";

export interface TrialFeedback {
  reasons: string[];
  note: string;
  contact_requested: boolean;
}

// `value` is what the event carries, in English whatever the display language
const REASONS = [
  {
    value: "A feature I need is missing",
    label: __("A feature I need is missing"),
  },
  {
    value: "Connecting my support email is taking too long",
    label: __("Connecting my support email is taking too long"),
  },
  {
    value: "I need to bring tickets from my current helpdesk",
    label: __("I need to bring tickets from my current helpdesk"),
  },
  {
    value: "I am not sure how to set up my team and SLAs",
    label: __("I am not sure how to set up my team and SLAs"),
  },
  { value: "Pricing is not clear", label: __("Pricing is not clear") },
];

const emit = defineEmits<{ submit: [feedback: TrialFeedback]; close: [] }>();

const picked = ref<string[]>([]);
const note = ref("");
const contact = ref(false);
const sent = ref(false);
const paused = ref(false);
const root = useTemplateRef<HTMLElement>("root");

const pickedReasons = computed(() =>
  REASONS.filter((reason) => picked.value.includes(reason.value))
);

const canSend = computed(
  () => picked.value.length > 0 || Boolean(note.value.trim()) || contact.value
);

function toggle(value: string) {
  picked.value = picked.value.includes(value)
    ? picked.value.filter((reason) => reason !== value)
    : [...picked.value, value];
}

useEventListener(window, "keydown", onKey);

// Mod+Enter sends; 1 to 5 toggle a reason, except while typing
function onKey(event: KeyboardEvent) {
  if (sent.value) return;
  if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
    event.preventDefault();
    return send();
  }
  const reason = REASONS[Number(event.key) - 1];
  const typing = (event.target as Element).closest?.(
    'textarea, input[type="text"]'
  );
  if (!reason || typing || event.metaKey || event.ctrlKey) return;
  event.preventDefault();
  toggle(reason.value);
}

async function send() {
  if (!canSend.value || sent.value || !root.value) return;
  emit("submit", {
    reasons: picked.value,
    note: note.value.trim(),
    contact_requested: contact.value,
  });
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

.check-circle,
.check-mark {
  fill: none;
  stroke: var(--ink-gray-8);
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
}
.check-circle {
  stroke-width: 2;
  stroke: var(--outline-gray-3);
  animation: draw 420ms cubic-bezier(0.65, 0, 0.35, 1) 120ms forwards;
}
.check-mark {
  stroke-width: 3;
  animation: draw 280ms cubic-bezier(0.65, 0, 0.35, 1) 460ms forwards;
}
.ring {
  border: 1.5px solid var(--outline-gray-3);
  opacity: 0;
  animation: ripple 700ms ease-out 520ms;
}
.spark {
  margin: -2px 0 0 -2px;
  opacity: 0;
  animation: spark 620ms cubic-bezier(0.2, 0.8, 0.2, 1) 520ms;
}

.rise {
  animation: rise 320ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
  animation-delay: calc(var(--d) * 50ms + 560ms);
}

.countdown {
  position: absolute;
  inset: auto 0 0 0;
  height: 2px;
  background: var(--outline-gray-3);
  transform-origin: left;
  animation: countdown 5000ms linear 600ms both;
}
.countdown.is-paused {
  animation-play-state: paused;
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
@keyframes draw {
  to {
    stroke-dashoffset: 0;
  }
}
@keyframes ripple {
  from {
    opacity: 0.8;
    transform: scale(1);
  }
  to {
    opacity: 0;
    transform: scale(1.7);
  }
}
@keyframes spark {
  0% {
    opacity: 1;
    transform: rotate(var(--a)) translateY(0) scale(1);
  }
  100% {
    opacity: 0;
    transform: rotate(var(--a)) translateY(-40px) scale(0.4);
  }
}
@keyframes countdown {
  from {
    transform: scaleX(1);
  }
  to {
    transform: scaleX(0);
  }
}

@media (prefers-reduced-motion: reduce) {
  .reason,
  .rise,
  .ring,
  .spark,
  .countdown,
  .reason-check.is-on :deep(input) {
    animation: none;
  }
  .check-circle,
  .check-mark {
    animation: none;
    stroke-dashoffset: 0;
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
