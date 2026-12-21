<template>
  <div>
    <Transition
      mode="out-in"
      enter-active-class="transition-opacity duration-200 ease-out motion-reduce:transition-none"
      leave-active-class="transition-opacity duration-200 ease-out motion-reduce:transition-none"
      enter-from-class="opacity-0"
      leave-to-class="opacity-0"
    >
      <TransitionGroup
        :key="list"
        tag="ul"
        class="relative"
        enter-active-class="transition-[opacity,filter] duration-500 ease-out motion-reduce:transition-none"
        leave-active-class="absolute inset-x-0 top-0 transition-[opacity,filter,transform] duration-300 ease-out motion-reduce:transition-none"
        move-class="transition-transform duration-500 ease-in-out motion-reduce:transition-none"
        enter-from-class="opacity-0 blur-sm"
        leave-to-class="-translate-y-3 opacity-0 blur-sm"
      >
        <li
          v-for="(line, index) in lines"
          :key="line.key"
          class="flex h-7 min-w-0 items-center gap-2 text-base"
        >
          <span
            class="size-4 shrink-0"
            :class="[
              line.icon,
              line.isFailed
                ? 'text-ink-red-5'
                : line.isDone
                ? 'text-ink-green-6'
                : isNewest(index)
                ? 'text-ink-gray-8'
                : 'text-ink-gray-5',
            ]"
            aria-hidden="true"
          />
          <span
            class="min-w-0 truncate"
            :class="
              line.isDone
                ? 'text-ink-green-6'
                : isNewest(index)
                ? 'text-ink-gray-9'
                : 'text-ink-gray-6'
            "
          >
            {{ line.text }}
          </span>
          <span
            class="min-w-0 flex-1 truncate text-sm"
            :class="line.isFailed ? 'text-ink-red-5' : 'text-ink-gray-5'"
          >
            {{ line.detail }}
          </span>
        </li>
        <!-- removed at once, as it would slide over the lines -->
        <li
          v-if="phase < PHASE.finished"
          key="next"
          class="flex h-7 items-center gap-2 [&.absolute]:hidden"
        >
          <LoadingIndicator class="size-4 text-ink-gray-6" />
          <Skeleton class="h-2 w-36 rounded-full" />
        </li>
      </TransitionGroup>
    </Transition>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import {
  errorText,
  host,
  path,
} from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { useIntervalFn } from "@vueuse/core";
import { LoadingIndicator, Skeleton } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { draftsReadyText, PHASE } from "./importDisplay";
import {
  FEED_SIZE,
  type ReadPage,
  type WebsiteImport,
} from "./websiteImportState";

type Line = {
  key: string;
  icon: string;
  text: string;
  detail?: string;
  isFailed?: boolean;
  isDone?: boolean;
};

const props = defineProps<{ current: WebsiteImport; phase: number }>();

// the finished line joins the drafting ones
const list = computed(() => Math.min(props.phase, PHASE.draft));
const lines = ref(linesNow().slice(0, 1));
watch(list, () => (lines.value = linesNow().slice(0, 1)));
watch(() => props.phase === PHASE.finished, showNextLine);
// pages are read in batches, but show one by one
useIntervalFn(showNextLine, 600);
const isNewest = (index: number) => index === lines.value.length - 1;

function showNextLine() {
  const latest = linesNow();
  const shown = latest.findIndex(
    (line) => line.key === lines.value.at(-1)?.key
  );
  const next = latest[shown + 1];
  if (next) lines.value = [...lines.value, next].slice(-FEED_SIZE);
}

function linesNow(): Line[] {
  if (props.phase === PHASE.find) return findingLines();
  if (props.phase === PHASE.read) return props.current.pages.map(pageLine);
  if (props.phase === PHASE.draft) return draftingLines();
  return [...draftingLines(), finishedLine()];
}

function findingLines(): Line[] {
  const site = host(props.current.url ?? "");
  const { before } = props.current;
  if (!before)
    return [
      {
        key: "find",
        icon: "lucide-globe",
        text: __("Looking for pages on {0}", [site]),
      },
    ];
  return [
    {
      key: "before",
      icon: "lucide-check",
      text: __("{0} pages already read", [before.pages]),
      detail: __("Their drafts stay as they are"),
    },
    {
      key: "find",
      icon: "lucide-globe",
      text: __("Looking for more pages on {0}", [site]),
    },
  ];
}

function pageLine(page: ReadPage): Line {
  return {
    key: page.url,
    icon: page.error ? "lucide-file-x" : "lucide-file-text",
    text: page.title || path(page.url),
    detail: page.error ? errorText(page.error) : path(page.url),
    isFailed: Boolean(page.error),
  };
}

function draftingLines(): Line[] {
  return [
    {
      key: "draft",
      icon: "lucide-file-text",
      text: __("Turning new pages into drafts"),
    },
    {
      key: "category",
      icon: "lucide-folder",
      text: __("Adding them to {0}", [props.current.category_name]),
    },
    {
      key: "unpublished",
      icon: "lucide-eye-off",
      text: __("Keeping them unpublished"),
      detail: __("Customers can't see drafts"),
    },
  ];
}

function finishedLine(): Line {
  return {
    key: "finished",
    icon: "lucide-circle-check",
    text: draftsReadyText(props.current),
    isDone: true,
  };
}
</script>
