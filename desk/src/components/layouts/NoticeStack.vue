<template>
  <template v-if="isSidebarCollapsed">
    <component
      :is="notice.vnode"
      v-for="notice in backToFront"
      :key="notice.key"
    />
  </template>
  <div
    v-else-if="notices.length"
    ref="stack"
    class="relative w-full shrink-0 transition-[height] duration-300"
    :style="{ height: foldedHeight && `${foldedHeight}px` }"
    @pointerenter="hover(true)"
    @pointerleave="hover(false)"
    @click="expanded = true"
    @focusin="expanded = true"
    @focusout="collapseWhenFocusLeaves"
  >
    <Transition
      enter-from-class="opacity-0"
      leave-to-class="opacity-0"
      enter-active-class="transition-opacity duration-300"
      leave-active-class="transition-opacity duration-300"
    >
      <div
        v-if="backdrop"
        class="pointer-events-none fixed z-[5] backdrop-blur-[2px]"
        :style="backdrop"
      />
    </Transition>
    <div
      class="absolute inset-x-0 bottom-0 z-10 flex flex-col bg-surface-sidebar"
    >
      <div
        v-for="(notice, index) in backToFront"
        :key="notice.key"
        :ref="(wrapper) => track(notice.key, wrapper)"
        class="relative overflow-clip border border-outline-gray-1 bg-surface-base transition-all duration-300 ease-out [&>[data-slot=sidebar-card]]:rounded-none [&>[data-slot=sidebar-card]]:border-0 [&_[data-slot]]:transition-opacity [&_[data-slot]]:duration-300"
        :class="[
          isEdge(notice) ? 'rounded-t-6 border-b-0' : 'rounded-6',
          isCompact(notice) && COMPACT,
        ]"
        :style="cardStyle(notice, backToFront.length - 1 - index)"
      >
        <component :is="notice.vnode" />
        <span
          v-if="notice === front"
          class="pointer-events-none absolute end-3.5 top-[18px] flex size-2 transition-opacity duration-300"
          :class="!isCompact(notice) && 'opacity-0'"
          aria-hidden="true"
        >
          <span
            v-if="frontColor !== 'gray'"
            class="absolute inset-0 animate-ping rounded-full opacity-60 motion-reduce:animate-none"
            :class="PULSE[frontColor]"
          />
          <span class="relative size-2 rounded-full" :class="DOT[frontColor]" />
        </span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useCardMeasures } from "@/composables/useCardMeasures";
import { onClickOutside } from "@vueuse/core";
import {
  Comment,
  computed,
  onBeforeUpdate,
  onUnmounted,
  ref,
  useSlots,
} from "vue";
import type { VNode } from "vue";

/**
 * Folds sidebar notices into a stack that fans out on hover, click or keyboard focus.
 * Each child renders one SidebarCard and has a unique `key`; put the most urgent first.
 */
defineProps<{ isSidebarCollapsed: boolean }>();

type Notice = { key: string; vnode: VNode };

// Folded, a card shows only its first row: everything after it fades out
const COMPACT =
  "[&_[data-slot=sidebar-card]>:not(:first-child)]:opacity-0 [&_div:has(>[data-slot=title])]:pe-3 [&_[data-slot=title]]:truncate";
const EDGE = 6;
const GAP = 6;
const STAGGER = 40;
const MAX_EDGES = 2;
// Folded, the front card shows a dot: green when nothing is urgent, pulsing amber or red when it is
const DOT: Record<string, string> = {
  gray: "bg-surface-green-4",
  amber: "bg-surface-amber-7",
  red: "bg-surface-red-7",
};
const PULSE: Record<string, string> = {
  amber: "bg-surface-amber-4",
  red: "bg-surface-red-4",
};

const { measures, track } = useCardMeasures();
const slots = useSlots();
// Slots are not reactive: re-read them whenever the parent re-renders this stack
const slotVersion = ref(0);
onBeforeUpdate(() => slotVersion.value++);
const notices = computed<Notice[]>(() => {
  void slotVersion.value;
  return (slots.default?.() ?? [])
    .filter((vnode) => vnode.type !== Comment)
    .map((vnode, index) => ({ key: String(vnode.key ?? index), vnode }));
});
const front = computed(() => notices.value[0]);
const frontColor = computed(() => {
  const color = front.value && measures[front.value.key]?.color;
  return color && color in DOT ? color : "gray";
});
const edges = computed(() => Math.min(notices.value.length - 1, MAX_EDGES));
const backToFront = computed(() => notices.value.slice().reverse());

const expanded = ref(false);
const stack = ref<HTMLElement | null>(null);
onClickOutside(stack, () => (expanded.value = false));

const backdrop = computed(() => {
  const sidebar = stack.value?.closest("[data-slot=sidebar]");
  if (!expanded.value || !sidebar) return null;
  const { top, left, width } = sidebar.getBoundingClientRect();
  // stops at the stack, so the sidebar items below stay sharp
  const bottom = stack.value!.getBoundingClientRect().bottom;
  return {
    top: `${top}px`,
    left: `${left}px`,
    width: `${width}px`,
    height: `${bottom - top}px`,
    background: "color-mix(in srgb, var(--surface-sidebar) 40%, transparent)",
  };
});

const isEdge = (notice: Notice) => !expanded.value && notice !== front.value;
const isCompact = (notice: Notice) => !expanded.value && notice === front.value;

function foldedCardHeight(notice: Notice) {
  return measures[notice.key]?.compact;
}

const foldedHeight = computed(() => {
  const frontHeight = front.value && foldedCardHeight(front.value);
  return frontHeight === undefined
    ? undefined
    : frontHeight + edges.value * EDGE;
});

function cardStyle(notice: Notice, depth: number) {
  if (expanded.value) return expandedStyle(notice, depth);
  if (depth === 0) {
    const folded = foldedCardHeight(notice);
    return { height: folded && `${folded}px` };
  }
  const hidden = depth > MAX_EDGES;
  return {
    height: hidden ? 0 : `${EDGE}px`,
    marginInline: `${depth * EDGE}px`,
    opacity: hidden ? 0 : 1,
    transitionDelay: `${(MAX_EDGES - depth) * STAGGER}ms`,
  };
}

function expandedStyle(notice: Notice, depth: number) {
  const measured = measures[notice.key];
  return {
    height: measured && `${measured.full}px`,
    marginBottom: depth ? `${GAP}px` : 0,
    transitionDelay: `${depth * STAGGER}ms`,
  };
}

let timer: ReturnType<typeof setTimeout> | undefined;
onUnmounted(() => clearTimeout(timer));

function collapseWhenFocusLeaves(event: FocusEvent) {
  if (!stack.value?.contains(event.relatedTarget as Node | null))
    expanded.value = false;
}

function hover(entering: boolean) {
  clearTimeout(timer);
  if (entering === expanded.value) return;
  timer = setTimeout(() => (expanded.value = entering), entering ? 150 : 250);
}
</script>
