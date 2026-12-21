import { __ } from "@/translation";
import { RUNNING } from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { countLabel } from "@helpdesk/shared/utils";
import {
  usePreferredReducedMotion,
  useTimeoutFn,
  useTransition,
} from "@vueuse/core";
import { computed, type Ref, ref, watch } from "vue";
import type { WebsiteImport } from "./websiteImportState";

export const PHASE = { find: 0, read: 1, draft: 2, finished: 3, closed: 4 };
// An import can outrun the eye, so each phase stays up at least this long.
const SHOWN_MS = [1400, 1200, 2200, 2500];

export type StepState = "done" | "active" | "pending";
export type Step = { label: string; state: StepState; result: string };
type Counts = {
  found: number;
  read: number;
  toRead: number;
  failed: number;
  drafts: number;
  isMore: boolean;
};

/** The phase on screen: follows the import one phase at a time, never faster than people can read. */
export function useShownPhase(current: Ref<WebsiteImport | null>) {
  const goal = computed(() => importPhase(current.value));
  const phase = ref(goal.value);
  const pause = useTimeoutFn(advance, () => SHOWN_MS[phase.value] ?? 0, {
    immediate: false,
  });

  watch([() => current.value?.name, goal], ([name, now], [before, last]) => {
    // another import, or this one reading on
    if (name !== before || now < last) return restart();
    if (!pause.isPending.value) advance();
  });

  function restart() {
    phase.value = goal.value;
    pause.start();
  }

  function advance() {
    if (phase.value >= goal.value) return;
    phase.value = hasNothingToShow() ? PHASE.closed : phase.value + 1;
    if (phase.value < PHASE.closed) pause.start();
  }

  /** It failed, was stopped by hand, or made no draft, so there is no success to walk through. */
  function hasNothingToShow() {
    if (goal.value < PHASE.closed) return false;
    const { status, stopped_reason, drafts_created } = current.value!;
    return (
      status === "Failed" || stopped_reason === "cancelled" || !drafts_created
    );
  }

  return phase;
}

function importPhase(current: WebsiteImport | null): number {
  if (!current) return PHASE.find;
  if (!RUNNING.includes(current.status ?? "")) return PHASE.closed;
  if (current.phase === "drafting") return PHASE.draft;
  return newPages(current).read ? PHASE.read : PHASE.find;
}

/** This round's pages, without those an earlier one already read. */
function newPages(current: WebsiteImport) {
  const {
    pages_crawled = 0,
    pages_failed = 0,
    page_limit = Infinity,
  } = current;
  // unknown until the first page of this visit arrives
  const found = current.pages_found ?? 0;
  const { pages, failed } = current.before ?? { pages: 0, failed: 0 };
  return {
    read: pages_crawled - pages,
    found: Math.max(found - pages, 0),
    toRead: Math.max(Math.min(found, page_limit) - pages, 0),
    failed: pages_failed - failed,
  };
}

/** The import's steps, with counts that roll up instead of jumping a batch at a time. */
export function useImportSteps(
  current: () => WebsiteImport,
  phase: () => number
) {
  const motion = usePreferredReducedMotion();
  const disabled = computed(() => motion.value === "reduce");
  const read = useTransition(() => newPages(current()).read, {
    duration: 700,
    disabled,
  });
  const drafts = useTransition(
    () => (phase() < PHASE.draft ? 0 : current().drafts_created ?? 0),
    { duration: 1500, disabled }
  );
  return computed(() =>
    importSteps(phase(), {
      ...newPages(current()),
      ...(phase() === PHASE.read ? { read: Math.round(read.value) } : {}),
      isMore: Boolean(current().before),
      drafts: Math.round(drafts.value),
    })
  );
}

function importSteps(phase: number, counts: Counts): Step[] {
  const results = [
    phase > PHASE.find && counts.found ? foundResult(counts) : "",
    readResult(phase, counts),
    phase >= PHASE.draft && counts.drafts
      ? countLabel(counts.drafts, __("1 draft"), __("{0} drafts"))
      : "",
  ];
  return [__("Find pages"), __("Read pages"), __("Create drafts")].map(
    (label, index) => ({
      label,
      result: results[index],
      state: index < phase ? "done" : index === phase ? "active" : "pending",
    })
  );
}

function foundResult({ found, isMore }: Counts): string {
  return isMore ? __("{0} more found", [found]) : __("{0} found", [found]);
}

function readResult(phase: number, { read, toRead, failed }: Counts): string {
  if (phase < PHASE.read) return "";
  if (phase === PHASE.read && toRead) return __("{0} of {1}", [read, toRead]);
  return failed
    ? __("{0} read, {1} failed", [read - failed, failed])
    : __("{0} read", [read]);
}

export function draftsReadyText(current: WebsiteImport): string {
  const drafts = current.drafts_created ?? 0;
  if (!drafts) return __("No new drafts");
  return current.before
    ? countLabel(
        drafts,
        __("1 more draft ready to review"),
        __("{0} more drafts ready to review")
      )
    : countLabel(
        drafts,
        __("1 draft ready to review"),
        __("{0} drafts ready to review")
      );
}
