<template>
  <section
    :aria-label="__('Summary')"
    class="flex w-full min-w-0 flex-col gap-2.5 rounded-5 border border-outline-gray-2 bg-surface-base px-3 py-2.5 text-base"
    data-testid="ticket-summary"
  >
    <div class="-my-1 flex min-h-7 items-center gap-2">
      <span class="font-medium text-ink-gray-8">{{ __("Summary") }}</span>
      <span v-if="generating" role="status" class="text-sm text-ink-gray-5">
        {{
          summary.emails === 1
            ? __("Reading 1 message…")
            : __("Reading {0} messages…", [summary.emails])
        }}
      </span>
      <Button
        v-else-if="staleHint && state === 'Ready'"
        class="ms-auto !text-ink-gray-6"
        variant="ghost"
        icon-left="lucide-refresh-cw"
        :label="__('Out of date')"
        :tooltip="staleHint"
        :aria-label="`${__('Out of date')}. ${staleHint}`"
        @click="summary.generate()"
      />
    </div>

    <div
      v-if="generating"
      aria-hidden="true"
      class="flex flex-col gap-2.5 py-1"
    >
      <div
        v-for="width in ['w-[94%]', 'w-[81%]', 'w-[52%]']"
        :key="width"
        class="h-2.5 animate-pulse rounded-full bg-surface-gray-2"
        :class="width"
      />
    </div>

    <div v-else-if="summary.text" class="relative">
      <!-- collapsed: the first block whole, a peek of the second under the fade -->
      <div
        ref="body"
        class="prose prose-v3 max-w-none text-ink-gray-8 [--prose-font-size:14px] [&>*+*]:mt-2.5"
        :class="
          collapsed &&
          '[&>*:nth-child(2)]:max-h-8 [&>*:nth-child(2)]:overflow-hidden [&>*:nth-child(n+3)]:hidden'
        "
        v-html="html"
      />
      <div
        v-if="collapsed"
        class="absolute inset-x-0 bottom-0 flex h-11 items-end justify-center bg-gradient-to-b from-transparent to-surface-base to-70%"
      >
        <Button
          :label="__('See more')"
          icon-right="lucide-chevron-down"
          aria-expanded="false"
          @click="expanded = true"
        />
      </div>
    </div>

    <div v-if="notice" class="flex items-center justify-between gap-3">
      <span :class="state === 'Failed' ? 'text-ink-red-6' : 'text-ink-gray-6'">
        {{ notice }}
      </span>
      <Button
        :label="state === 'Failed' ? __('Try again') : __('Summarize')"
        :icon-left="
          state === 'Failed' ? 'lucide-refresh-cw' : 'lucide-sparkles'
        "
        @click="summary.generate()"
      />
    </div>

    <div
      v-if="showFooter"
      class="flex items-center gap-0.5 border-t border-outline-gray-1 pt-2"
    >
      <!-- aria-disabled, not disabled: a disabled button drops focus to the page -->
      <template v-if="summary.row?.can_rate">
        <Button
          variant="ghost"
          icon="lucide-thumbs-up"
          :class="thumbClass('Up')"
          :aria-label="__('Good summary')"
          :aria-pressed="rating === 'Up'"
          :aria-disabled="Boolean(rating)"
          @click="rate('Up')"
        />
        <Popover
          v-model:open="asking"
          trigger="manual"
          side="top"
          align="start"
        >
          <template #trigger>
            <Button
              ref="down"
              variant="ghost"
              icon="lucide-thumbs-down"
              :class="thumbClass('Down')"
              :aria-label="__('Bad summary')"
              :aria-pressed="rating === 'Down'"
              :aria-expanded="asking"
              :aria-disabled="Boolean(rating)"
              @click="rate('Down')"
            />
          </template>
          <template #default>
            <form
              ref="reasons"
              class="flex w-[min(22rem,calc(100vw-2rem))] flex-col gap-3 p-3"
              :aria-label="__('What was wrong?')"
              data-testid="summary-reasons"
              @submit.prevent="sendReason"
            >
              <div class="-my-1 flex items-center justify-between gap-2">
                <span class="text-base-medium text-ink-gray-8">
                  {{ __("What was wrong?") }}
                </span>
                <Button
                  variant="ghost"
                  icon="lucide-x"
                  :aria-label="__('Close')"
                  @click="asking = false"
                />
              </div>
              <div class="flex flex-wrap gap-1.5">
                <Button
                  v-for="reason in REASONS"
                  :key="reason.value"
                  :label="reason.label"
                  :variant="
                    picked.includes(reason.value) ? 'subtle' : 'outline'
                  "
                  :icon-left="
                    picked.includes(reason.value) ? 'lucide-check' : undefined
                  "
                  :aria-pressed="picked.includes(reason.value)"
                  @click="toggleReason(reason.value)"
                />
              </div>
              <Textarea
                v-model="note"
                :rows="2"
                :maxlength="400"
                :placeholder="__('Add a note (optional)')"
                :aria-label="__('Note')"
              />
              <p class="text-p-xs text-ink-gray-5">
                {{
                  __(
                    "Your admin sees this. It never changes summaries on other tickets."
                  )
                }}
              </p>
              <div class="flex justify-end">
                <Button
                  type="submit"
                  variant="solid"
                  :label="__('Submit')"
                  :loading="sending"
                  :disabled="!picked.length && !note.trim()"
                />
              </div>
            </form>
          </template>
        </Popover>
      </template>
      <span
        role="status"
        class="min-w-0 text-sm leading-tight text-ink-gray-5"
        :class="{ 'ms-1.5': summary.row?.can_rate }"
      >
        {{ ratingNote || updated }}
      </span>
      <span class="flex-1" />
      <Button
        variant="ghost"
        icon="lucide-copy"
        :tooltip="__('Copy')"
        :aria-label="__('Copy summary')"
        @click="copyToClipboard(summary.text, __('Summary copied'))"
      />
      <Button
        variant="ghost"
        icon="lucide-refresh-cw"
        :tooltip="__('Regenerate')"
        :aria-label="__('Regenerate summary')"
        @click="summary.generate()"
      />
      <Button
        v-if="hasMore"
        variant="ghost"
        icon="lucide-chevron-up"
        :tooltip="__('See less')"
        :aria-label="__('See less')"
        aria-expanded="true"
        @click="expanded = false"
      />
    </div>
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  copyToClipboard,
  getErrorMessage,
  timeAgo,
} from "@helpdesk/shared/utils";
import DOMPurify from "dompurify";
import { Button, call, Popover, Textarea, toast } from "frappe-ui";
import { marked } from "marked";
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";
import { useTicketSummary } from "./ticketSummary";

const props = defineProps<{
  ticketId: string;
  // why the summary is out of date, or empty when it is not
  staleHint?: string;
}>();

// a reveal never takes longer than this, however long the text
const REVEAL_MS = 1000;
const WORD_MS = 22;

const FEEDBACK_API = "helpdesk.ai.summary.api";
// values are stored on the Flow Run and counted by the Feedback tab
const REASONS = [
  { value: "Wrong facts", label: __("Wrong facts") },
  { value: "Missed something", label: __("Missed something") },
  { value: "Too long", label: __("Too long") },
  { value: "Unclear", label: __("Unclear") },
];

const summary = useTicketSummary(props.ticketId);
const body = useTemplateRef<HTMLElement>("body");
const expanded = ref(false);
const revealing = ref(false);

// this agent's click, kept per run: a regenerated summary starts unrated
const given = ref<{ run?: string; rating?: "Up" | "Down" }>({});
const asking = ref(false);
const sending = ref(false);
const picked = ref<string[]>([]);
const note = ref("");
const down = useTemplateRef<{ $el: HTMLElement }>("down");
const reasons = useTemplateRef<HTMLFormElement>("reasons");
// a manual Popover returns focus nowhere on close; bring it back to 👎
watch(asking, (open) => {
  const focused = document.activeElement;
  if (
    open ||
    (focused && focused !== document.body && !reasons.value?.contains(focused))
  )
    return;
  down.value?.$el.focus();
});
const mine = computed(() =>
  given.value.run && given.value.run === summary.row?.run
    ? given.value.rating
    : undefined
);
const rating = computed(() => mine.value || summary.row?.rating || null);
const ratingNote = computed(() => {
  if (mine.value === "Up") return __("Thanks for the feedback");
  if (mine.value === "Down") return __("Feedback saved");
  return rating.value ? __("Feedback already given") : "";
});

// aria-disabled keeps the Button's normal look, so a locked thumb copies its disabled one
function thumbClass(value: "Up" | "Down") {
  if (!rating.value) return "";
  return rating.value === value
    ? "!bg-surface-gray-3 !text-ink-gray-8 !cursor-default"
    : "!text-ink-gray-4 !cursor-default hover:!bg-transparent active:!bg-transparent";
}

async function rate(value: "Up" | "Down") {
  const run = summary.row?.run;
  if (!run || rating.value) return;
  // set first, so the buttons lock before the request returns
  given.value = { run, rating: value };
  try {
    await call(`${FEEDBACK_API}.rate`, {
      ticket: props.ticketId,
      run,
      rating: value,
    });
  } catch (error) {
    given.value = {};
    toast.error(getErrorMessage(error, false, __("Could not save feedback")));
    summary.load();
    return;
  }
  if (value === "Down") {
    picked.value = [];
    note.value = "";
    asking.value = true;
  }
}

function toggleReason(value: string) {
  picked.value = picked.value.includes(value)
    ? picked.value.filter((r) => r !== value)
    : [...picked.value, value];
}

async function sendReason() {
  sending.value = true;
  try {
    await call(`${FEEDBACK_API}.add_reason`, {
      ticket: props.ticketId,
      run: given.value.run,
      reasons: picked.value,
      note: note.value,
    });
    asking.value = false;
  } catch (error) {
    toast.error(getErrorMessage(error, false, __("Could not save feedback")));
  } finally {
    sending.value = false;
  }
}

const state = computed(() => summary.row?.state);
const generating = computed(() => state.value === "Generating");
// The model reads internal comments, and an injected image or style URL would send
// them out on page load. Only text tags are kept; a link needs a click.
const SAFE_HTML = {
  ALLOWED_TAGS: [
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "del",
    "s",
    "ul",
    "ol",
    "li",
    "a",
    "code",
    "pre",
    "blockquote",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
  ],
  ALLOWED_ATTR: ["href", "title", "start"],
};
const html = computed(() =>
  DOMPurify.sanitize(
    marked.parse(summary.text, { async: false }) as string,
    SAFE_HTML
  )
);
const hasMore = computed(
  () => marked.lexer(summary.text).filter((t) => t.type !== "space").length > 1
);
const collapsed = computed(() => hasMore.value && !expanded.value);
const showFooter = computed(
  () =>
    !generating.value &&
    !revealing.value &&
    Boolean(summary.text) &&
    !collapsed.value
);
const updated = computed(() =>
  summary.row?.generated_on
    ? __("Updated {0}", [timeAgo(summary.row.generated_on)])
    : ""
);
const notice = computed(() => {
  if (generating.value) return "";
  if (state.value === "Failed")
    return summary.text
      ? __("Couldn't update. Showing the last summary.")
      : __("Couldn't create a summary.");
  return summary.row ? "" : __("No summary yet.");
});

watch(
  () => summary.revealed,
  async () => {
    revealing.value = true;
    await nextTick();
    const words = body.value ? wrapWords(body.value) : [];
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      revealing.value = false;
      return;
    }
    const step = Math.min(WORD_MS, REVEAL_MS / Math.max(words.length, 1));
    words.forEach((word, i) =>
      word.animate(
        [
          { opacity: 0, filter: "blur(3px)" },
          { opacity: 1, filter: "none" },
        ],
        {
          duration: 350,
          delay: i * step,
          easing: "ease-out",
          fill: "backwards",
        }
      )
    );
    setTimeout(() => (revealing.value = false), words.length * step + 350);
  }
);

// Wraps each word of the rendered text in a span; the next render replaces them.
function wrapWords(root: HTMLElement): HTMLElement[] {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const texts: Text[] = [];
  while (walker.nextNode()) texts.push(walker.currentNode as Text);
  const words: HTMLElement[] = [];
  for (const text of texts) {
    const parts = text.data.split(/(\s+)/);
    text.replaceWith(
      ...parts.map((part) => {
        if (!part.trim()) return part;
        const span = document.createElement("span");
        span.textContent = part;
        words.push(span);
        return span;
      })
    );
  }
  return words;
}
</script>
