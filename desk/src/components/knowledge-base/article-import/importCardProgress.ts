import {
  isRunning,
  pagesToRead,
} from "@helpdesk/shared/settings/ArticleImport/articleImport";
import { useTimeoutFn } from "@vueuse/core";
import { computed, type Ref, ref, watch } from "vue";
import type { CurrentImport } from "./articleImportState";

export const PHASE = { find: 0, read: 1, draft: 2, ended: 3 };
// An import can outrun the eye, so each phase stays up at least this long.
const MINIMUM_PHASE_MS = [1400, 1200, 2200];

/** The phase on screen: follows the import one phase at a time, never faster than people can read. */
export function useShownPhase(current: Ref<CurrentImport | null>) {
  const targetPhase = computed(() => targetPhaseOf(current.value));
  const shownPhase = ref(targetPhase.value);
  const phaseTimer = useTimeoutFn(
    advance,
    () => MINIMUM_PHASE_MS[shownPhase.value] ?? 0,
    { immediate: false }
  );

  watch(
    [() => current.value?.name, targetPhase],
    ([name, target], [previousName, previousTarget]) => {
      // another import, or this one run again
      if (name !== previousName || target < previousTarget) restart();
      else if (!phaseTimer.isPending.value) advance();
    }
  );

  function restart() {
    shownPhase.value = targetPhase.value;
    phaseTimer.start();
  }

  function advance() {
    if (shownPhase.value >= targetPhase.value) return;
    shownPhase.value = hasNothingToShow() ? PHASE.ended : shownPhase.value + 1;
    if (shownPhase.value < PHASE.ended) phaseTimer.start();
  }

  /** It failed, was paused by hand, or made no draft, so there is no success to walk through. */
  function hasNothingToShow() {
    if (targetPhase.value < PHASE.ended) return false;
    const { status, stopped_reason, drafts_created } = current.value!;
    return (
      status === "Failed" || stopped_reason === "cancelled" || !drafts_created
    );
  }

  return shownPhase;
}

function targetPhaseOf(current: CurrentImport | null): number {
  if (!current) return PHASE.find;
  if (!isRunning(current)) return PHASE.ended;
  if (current.phase === "drafting") return PHASE.draft;
  // a resumed import reads on at once, from the pages its first part found
  return current.pages_crawled ? PHASE.read : PHASE.find;
}

type PageCounts = { read: number; toRead: number };

/** Pages the import has read, and how many it may read. A resumed import counts on from the pages read before. */
export function pagesSoFar(current: CurrentImport): PageCounts {
  // unknown until the first page of this visit arrives
  const toRead = current.pages_found ? pagesToRead(current) : 0;
  return { read: current.pages_crawled ?? 0, toRead };
}

// a pace from the first seconds swings too much to show
const STEADY_MS = 3000;

/** Minutes until the pages left are read, at the pace seen on this page. Null until the pace is steady. */
export function useMinutesLeft(pageCounts: Ref<PageCounts>) {
  let paceStart = { at: Date.now(), read: pageCounts.value.read };
  const minutes = ref<number | null>(null);

  watch(pageCounts, ({ read, toRead }) => {
    // another import, or this one run again
    if (read < paceStart.read) paceStart = { at: Date.now(), read };
    const elapsed = Date.now() - paceStart.at;
    const pace = (read - paceStart.read) / elapsed;
    const isPaceSteady = elapsed >= STEADY_MS && pace > 0 && toRead > read;
    minutes.value = isPaceSteady
      ? Math.ceil((toRead - read) / pace / 60000)
      : null;
  });

  return minutes;
}
