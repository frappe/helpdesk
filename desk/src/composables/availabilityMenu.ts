import { useAgentStatusStore } from "@/stores/agentStatus";
import {
  expiryLabel,
  expiryPresets,
  type ExpiryPreset,
} from "@/stores/statusExpiry";
import { __ } from "@/translation";
import { menuGroup } from "@/utils";
import { computed, h } from "vue";

/**
 * The signed-in agent's availability as menu rows: the bare row, and a row whose submenu picks a status.
 * There an away status opens a second submenu for how long it lasts; `openCustomTimer` is its date and time row.
 */
export function useAvailabilityMenu(openCustomTimer?: () => void) {
  const agentStatusStore = useAgentStatusStore();

  const availabilityMenuItem = computed(() => ({
    ...availabilityRow.value,
    slots: { label: statusWithExpiry },
    submenu: agentStatusStore.statusOptions.map(statusRow),
  }));

  const availabilityRow = computed(() => ({
    label: agentStatusStore.myStatus
      ? __(agentStatusStore.myStatus)
      : __("Set status"),
    icon: statusDot(agentStatusStore.myStatus),
  }));

  return { availabilityRow, availabilityMenuItem };

  // the row reads the status and, muted beside it, when it clears
  function statusWithExpiry() {
    const until = expiryLabel(agentStatusStore.myStatusExpiresOn);
    return h("div", { class: "flex min-w-0 items-baseline gap-2" }, [
      h("span", { class: "truncate" }, availabilityRow.value.label),
      until && mutedText(__("until {0}", [until])),
    ]);
  }

  function statusRow(status: string) {
    const isCurrent = status === agentStatusStore.myStatus;
    const row = { label: __(status), icon: statusDot(status) };
    if (agentStatusStore.statusCanExpire(status)) {
      return { ...row, selected: isCurrent, submenu: durationRows(status) };
    }
    const onClick = () => agentStatusStore.setMyStatus(status);
    return { ...row, ...checked(isCurrent), onClick };
  }

  function durationRows(status: string) {
    const presets = expiryPresets().map((preset) => presetRow(status, preset));
    if (!openCustomTimer) return [menuGroup(presets)];
    return [menuGroup(presets), menuGroup([customRow(status)])];
  }

  function presetRow(status: string, preset: ExpiryPreset) {
    const isPicked =
      status === agentStatusStore.myStatus &&
      agentStatusStore.isExpiryPresetActive(preset);
    return {
      label: preset.label,
      ...checked(isPicked),
      onClick: () => setStatusFor(status, preset),
    };
  }

  function customRow(status: string) {
    return {
      label: __("Custom"),
      icon: "lucide-calendar",
      onClick: () => {
        agentStatusStore.setMyStatus(status);
        openCustomTimer?.();
      },
    };
  }

  function setStatusFor(status: string, timer: ExpiryPreset) {
    // the server gives a new status sent without a timer its default one, so Never clears it in a second save
    if (timer.never) agentStatusStore.setMyStatus(status);
    if (status === agentStatusStore.myStatus) {
      agentStatusStore.applyExpiryPreset(timer);
    } else {
      agentStatusStore.setMyStatus(status, { timer });
    }
  }

  // The menu sizes icons to 16px; the dot is centred in that box so labels line up.
  function statusDot(status: string) {
    const color = agentStatusStore.statusColor(status);
    return () =>
      h("span", { class: "flex items-center justify-center" }, [
        h("span", { class: ["size-2.5 shrink-0 rounded-full", color] }),
      ]);
  }
}

function mutedText(text: string) {
  return h("span", { class: "shrink-0 text-sm text-ink-gray-5" }, text);
}

// `selected` only shades the row; the check goes in its suffix
function checked(selected: boolean) {
  const check = () =>
    h("span", { class: "lucide-check size-4 text-ink-gray-6" });
  return { selected, slots: { suffix: () => (selected ? check() : null) } };
}
