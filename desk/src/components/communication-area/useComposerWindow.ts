import { showCommentBox, showEmailBox } from "@/pages/ticket/modalStates";
import { onClickOutside, useEventListener } from "@vueuse/core";
import type { WindowMode } from "frappe-ui/experimental";
import { computed, nextTick, ref, watch, type Ref } from "vue";
import { useDockedResize } from "./useDockedResize";
import { useModeTransition } from "./useModeTransition";

const WINDOW_STORAGE_KEY = "composerWindow";

// Overlays and controls that live outside the composer but belong to it.
const IGNORED_SELECTORS = [
  ".activity-timeline",
  ".tippy-content",
  ".PopoverContent",
  '[role="dialog"]',
  '[role="presentation"]',
  '[role="menu"]',
  ".dialog-overlay",
  "[data-reka-popper-content-wrapper]",
  // the editor's table and selection menus are teleported to the body
  '[data-slot="table-menu"]',
  '[data-slot="table-size-picker"]',
  '[data-slot="bubble-menu"]',
  '[data-slot="floating-menu"]',
  // Grammarly suggestions appear outside the box, allow them to stop collapsing.
  "grammarly-extension",
  "grammarly-popups",
  "[data-grammarly-part]",
];

const OPEN_MENU = "[data-slot='content'][data-state='open']";
// mentions, slash commands, link and table pickers; mounted only while open
const EDITOR_POPUP = ".editor-popover";
const OPEN_POPUP = `${OPEN_MENU}, ${EDITOR_POPUP}`;

/**
 * Whether the composer window is open, docked or floating, and how it moves
 * between those: always opens docked, collapsed to the pill on Escape or an
 * outside click.
 */
export function useComposerWindow(options: {
  ticketId: string;
  isMobileView: Readonly<Ref<boolean>>;
  pill: Ref<HTMLElement | null>;
  root: Ref<HTMLElement | null>;
  column: Ref<HTMLElement | null>;
}) {
  const { ticketId, isMobileView, pill, root, column } = options;

  const windowOpen = computed(() => showEmailBox.value || showCommentBox.value);
  const windowMode = ref<WindowMode>("docked");

  // a closed composer must not restore as floating
  const savedWindow = localStorage.getItem(WINDOW_STORAGE_KEY);
  if (savedWindow && !windowOpen.value) {
    localStorage.setItem(
      WINDOW_STORAGE_KEY,
      JSON.stringify({ ...JSON.parse(savedWindow), mode: "docked" })
    );
  }
  // remount so the tab indicator is measured unscaled
  const tabsKey = ref(0);

  const docked = useDockedResize({
    windowMode,
    column,
    root,
    onCollapse: closeComposer,
    onReopen: reopenComposer,
  });

  useModeTransition(
    windowMode,
    () =>
      document.querySelector<HTMLElement>(
        `.ticket-composer-window[data-composer="${ticketId}"]`
      ),
    () => pill.value,
    () => tabsKey.value++
  );

  // reset on close, so a reopen is docked unless popOut asks for floating
  watch(windowOpen, (open) => {
    if (!open) windowMode.value = "docked";
    else if (windowMode.value === "docked") nextTick(docked.growFromPill);
  });

  // if mobile view switch to docked
  watch([isMobileView, windowMode], ([mobile, mode]) => {
    if (mobile && mode !== "docked") {
      windowMode.value = "docked";
    }
  });

  // the channel a held drag closed, so dragging back up reopens the same one
  let closedChannel = { email: false, comment: false };

  function closeComposer() {
    closedChannel = {
      email: showEmailBox.value,
      comment: showCommentBox.value,
    };
    showEmailBox.value = false;
    showCommentBox.value = false;
  }

  function reopenComposer() {
    showEmailBox.value = closedChannel.email;
    showCommentBox.value = closedChannel.comment;
  }

  function popOut() {
    windowMode.value = "floating";
  }

  //handles unexpected closing in case a popover is open
  function onEscape(event: KeyboardEvent) {
    // the editor closes its own popups
    if (document.querySelector(EDITOR_POPUP)) return;
    event.stopPropagation();
    if (!document.querySelector(OPEN_MENU)) {
      collapseToPill();
      return;
    }
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  }

  // hand focus to the pill, an open recipient list only closes once focus moves away
  async function collapseToPill() {
    if (windowMode.value === "docked") await docked.shrinkToPill();
    else closeComposer();
    nextTick(() => pill.value?.focus());
  }

  function isIgnored(event: Event): boolean {
    const target = event.target as HTMLElement | null;
    return Boolean(target?.closest?.(IGNORED_SELECTORS.join(", ")));
  }

  // A popup closes on pointerdown, before the outside click lands: check both moments.
  let popupOpenOnPress = false;
  useEventListener(
    window,
    "pointerdown",
    () => (popupOpenOnPress = Boolean(document.querySelector(OPEN_POPUP))),
    { capture: true }
  );

  onClickOutside(
    root,
    (event) => {
      // only the docked composer closes on outside clicks, a floating one sits outside the page flow
      if (!windowOpen.value || windowMode.value !== "docked") return;
      if (docked.justResized.value) return;
      if (popupOpenOnPress || document.querySelector(OPEN_POPUP)) return;
      if (isIgnored(event)) return;
      docked.shrinkToPill();
    },
    { ignore: IGNORED_SELECTORS }
  );

  return {
    WINDOW_STORAGE_KEY,
    windowOpen,
    windowMode,
    tabsKey,
    popOut,
    onEscape,
    collapseToPill,
    dockedHeight: docked.dockedHeight,
    dockedBodyStyle: docked.dockedBodyStyle,
    isResizing: docked.isResizing,
    startDockedResize: docked.startDockedResize,
    resizeDockedBy: docked.resizeDockedBy,
  };
}
