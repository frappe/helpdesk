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
      <!-- the rating buttons go first, on the left -->
      <span v-if="updated" class="text-sm text-ink-gray-5">{{ updated }}</span>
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
import { copyToClipboard, timeAgo } from "@helpdesk/shared/utils";
import DOMPurify from "dompurify";
import { Button } from "frappe-ui";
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

const summary = useTicketSummary(props.ticketId);
const body = useTemplateRef<HTMLElement>("body");
const expanded = ref(false);

const state = computed(() => summary.row?.state);
const generating = computed(() => state.value === "Generating");
// model output quotes ticket text, so it is sanitized like an email
const html = computed(() =>
  DOMPurify.sanitize(marked.parse(summary.text, { async: false }) as string)
);
const hasMore = computed(
  () => marked.lexer(summary.text).filter((t) => t.type !== "space").length > 1
);
const collapsed = computed(() => hasMore.value && !expanded.value);
const showFooter = computed(
  () =>
    !generating.value &&
    !summary.revealing &&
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
  () => summary.revealing,
  async (on) => {
    if (!on) return;
    await nextTick();
    const words = body.value ? wrapWords(body.value) : [];
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      summary.revealing = false;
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
    setTimeout(() => (summary.revealing = false), words.length * step + 350);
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
