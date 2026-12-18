import { useEventListener, useStorage, useWindowSize } from "@vueuse/core";
import type { WindowMode } from "frappe-ui/experimental";
import { computed, ref, type Ref } from "vue";

//mininum size of the composer upto which no collapse into docked state
const MIN_BODY_HEIGHT = 80;
const COLLAPSE_HEIGHT = 0;
// max height from top upto which it panel can be dragged
const THREAD_PEEK = 64;
// with the wrapper's 12px bottom padding this matches the 60px pill row, so the swap doesn't move the thread
const PILL_HEIGHT = 48;
const COLLAPSE_MS = 220;

// dragging the docked title bar sets the message area height, 0 means natural
export function useDockedResize(options: {
  windowMode: Readonly<Ref<WindowMode>>;
  column: Ref<HTMLElement | null>;
  root: Ref<HTMLElement | null>;
  onCollapse: () => void;
}) {
  const { windowMode, column, root, onCollapse } = options;
  const dockedHeight = useStorage("helpdesk-composer-height", 0);
  const { height: viewportHeight } = useWindowSize();

  // on toggle of cc and bcc increase the body height upwards
  const dockedBodyStyle = computed(() =>
    windowMode.value === "docked" && dockedHeight.value > 0
      ? { "--composer-body-height": `${clampBodyHeight(dockedHeight.value)}px` }
      : undefined
  );

  function clampBodyHeight(value: number) {
    const floor =
      resizing.value || collapsing.value ? COLLAPSE_HEIGHT : MIN_BODY_HEIGHT;
    return Math.min(
      Math.max(value, floor),
      Math.round(viewportHeight.value * 0.7)
    );
  }

  // the live drag, null when there is none so the listeners below just no-op
  const resizing = ref<{
    startY: number;
    startHeight: number;
    minY: number;
    // set when the drag opened the composer from the pill: the height to restore if it's dropped shut
    restoreHeight?: number;
  } | null>(null);
  const collapsing = ref(false);
  const isResizing = computed(() => resizing.value !== null);
  // A pointer released outside the window must not count as an outside click.
  const justResized = ref(false);

  function animatedWindow() {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return null;
    return (
      root.value?.querySelector<HTMLElement>(".ticket-composer-window") ?? null
    );
  }

  /** Shrinks the docked window from its current height into the pill, then closes it. */
  async function shrinkToPill() {
    const win = animatedWindow();
    if (collapsing.value) return;
    if (!win) return onCollapse();
    collapsing.value = true;
    win.style.overflow = "hidden";
    const from = win.getBoundingClientRect().height;
    await win
      .animate([{ height: `${from}px` }, { height: `${PILL_HEIGHT}px` }], {
        duration: COLLAPSE_MS,
        easing: "cubic-bezier(0.4, 0, 0.2, 1)",
        fill: "forwards",
      })
      .finished.catch(() => {});
    onCollapse();
    win.getAnimations().forEach((animation) => animation.cancel());
    win.style.overflow = "";
    collapsing.value = false;
  }

  /** Grows the just-opened docked window out of the pill to its full height. */
  function growFromPill() {
    if (resizing.value) return;
    const win = animatedWindow();
    const to = win?.getBoundingClientRect().height;
    if (!win || !to) return;
    win.style.overflow = "hidden";
    win
      .animate([{ height: `${PILL_HEIGHT}px` }, { height: `${to}px` }], {
        duration: COLLAPSE_MS,
        easing: "cubic-bezier(0.2, 0, 0, 1)",
      })
      .finished.catch(() => {})
      .then(() => (win.style.overflow = ""));
  }

  /** Drag-collapse: the stored height comes back so reopening starts where the drag began. */
  async function collapseTo(height: number) {
    await shrinkToPill();
    dockedHeight.value = clampBodyHeight(height);
  }

  /** fromPill: the drag opens the composer and grows its body from zero. */
  function startDockedResize(event: PointerEvent, fromPill = false) {
    const grabbed = event.currentTarget as HTMLElement;
    const restoreHeight = fromPill ? dockedHeight.value : undefined;
    if (fromPill) dockedHeight.value = 1;
    resizing.value = {
      startY: event.clientY,
      startHeight: fromPill ? 0 : currentBodyHeight(),
      restoreHeight,
      // highest point the handle can be dragged to; CC/BCC rows can already
      // have grown the panel past it, and the drag must not snap it back
      minY: Math.min(
        threadTop() + (event.clientY - grabbed.getBoundingClientRect().top),
        event.clientY
      ),
    };

    try {
      (root.value ?? grabbed).setPointerCapture(event.pointerId);
    } catch {}
  }

  function threadTop() {
    const thread = document.querySelector(
      "[role='tabpanel'][data-state='active']"
    );
    return thread ? thread.getBoundingClientRect().top + THREAD_PEEK : 0;
  }

  function currentBodyHeight() {
    if (dockedHeight.value) return dockedHeight.value;
    //get exisiting height from the composer and set the other composer to same height
    const bodies =
      column.value?.querySelectorAll<HTMLElement>(".composer-body");
    const heights = Array.from(bodies ?? [], (body) => body.offsetHeight);
    return heights.length ? Math.min(...heights) : 0;
  }

  function resizeDockedBy(delta: number) {
    dockedHeight.value = clampBodyHeight(currentBodyHeight() + delta);
  }

  useEventListener(window, "pointermove", (event: PointerEvent) => {
    if (!resizing.value) return;
    if (
      resizing.value.restoreHeight !== undefined &&
      !resizing.value.startHeight
    )
      alignToPointer(resizing.value);
    const { startY, startHeight, minY, restoreHeight } = resizing.value;
    const next = startHeight + (startY - Math.max(event.clientY, minY));
    if (next > COLLAPSE_HEIGHT || restoreHeight !== undefined) {
      // 0 means natural height, so a drag from the pill holds 1px
      dockedHeight.value = Math.max(clampBodyHeight(next), 1);
      return;
    }
    // dragged shut: the drag ends here and the window animates the rest
    endDrag();
    collapseTo(startHeight);
  });
  useEventListener(window, "pointerup", stopDockedResize);

  // a drag from the pill opens a window taller than the pill: offset so its top edge meets the pointer
  function alignToPointer(drag: { startY: number; startHeight: number }) {
    const top = animatedWindow()?.getBoundingClientRect().top;
    if (top) drag.startHeight = 1 - (drag.startY - top);
  }
  useEventListener(window, "pointercancel", stopDockedResize);

  function stopDockedResize() {
    if (!resizing.value) return;
    const { startHeight, restoreHeight } = resizing.value;
    const squeezed = dockedHeight.value < MIN_BODY_HEIGHT;
    endDrag();
    if (!squeezed) return;
    if (restoreHeight === undefined) collapseTo(startHeight);
    else shrinkToPill().then(() => (dockedHeight.value = restoreHeight));
  }

  function endDrag() {
    resizing.value = null;
    justResized.value = true;
    // The click event fires after pointerup; lift the guard a task later.
    setTimeout(() => (justResized.value = false), 0);
  }

  return {
    dockedHeight,
    dockedBodyStyle,
    isResizing,
    justResized,
    startDockedResize,
    resizeDockedBy,
    shrinkToPill,
    growFromPill,
  };
}
