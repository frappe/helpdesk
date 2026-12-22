import { __ } from "@/translation";
import { RUNNING } from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { countLabel } from "@helpdesk/shared/utils";
import { useTimeoutFn } from "@vueuse/core";
import { computed, type Ref, ref, watch } from "vue";
import type { WebsiteImport } from "./websiteImportState";

export const PHASE = { find: 0, read: 1, draft: 2, closed: 3 };
// An import can outrun the eye, so each phase stays up at least this long.
const SHOWN_MS = [1400, 1200, 2200];

/** The phase on screen: follows the import one phase at a time, never faster than people can read. */
export function useShownPhase(current: Ref<WebsiteImport | null>) {
  const targetPhase = computed(() => importPhase(current.value));
  const phase = ref(targetPhase.value);
  const phaseTimer = useTimeoutFn(advance, () => SHOWN_MS[phase.value] ?? 0, {
    immediate: false,
  });

  watch(
    [() => current.value?.name, targetPhase],
    ([name, now], [before, last]) => {
      // another import, or this one reading on
      if (name !== before || now < last) return restart();
      if (!phaseTimer.isPending.value) advance();
    }
  );

  function restart() {
    phase.value = targetPhase.value;
    phaseTimer.start();
  }

  function advance() {
    if (phase.value >= targetPhase.value) return;
    phase.value = hasNothingToShow() ? PHASE.closed : phase.value + 1;
    if (phase.value < PHASE.closed) phaseTimer.start();
  }

  /** It failed, was stopped by hand, or made no draft, so there is no success to walk through. */
  function hasNothingToShow() {
    if (targetPhase.value < PHASE.closed) return false;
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
  return pagesThisRun(current).read ? PHASE.read : PHASE.find;
}

/** Pages read on this visit, and how many it may read. A resumed import does not count the pages read before. */
export function pagesThisRun(current: WebsiteImport) {
  const { pages_crawled = 0, page_limit = Infinity } = current;
  // unknown until the first page of this visit arrives
  const found = current.pages_found ?? 0;
  const before = current.before?.pages ?? 0;
  return {
    read: pages_crawled - before,
    toRead: Math.max(Math.min(found, page_limit) - before, 0),
  };
}

export function pagesReadText(current: WebsiteImport): string {
  const { read, toRead } = pagesThisRun(current);
  return toRead ? __("{0} of {1}", [read, toRead]) : String(read);
}

export function newDraftsText(current: WebsiteImport): string {
  const drafts = current.drafts_created ?? 0;
  if (!drafts) return __("No new drafts");
  return countLabel(drafts, __("1 new draft"), __("{0} new drafts"));
}
