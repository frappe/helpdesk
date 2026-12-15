import { useAgentStatusStore } from "@/stores/agentStatus";
import {
  expiryLabel,
  expiryPresets,
  type ExpiryPreset,
} from "@/stores/statusExpiry";
import { __ } from "@/translation";
import { computed, h } from "vue";

// `selected` only shades the row; the check goes in its suffix
const checked = (selected: boolean) => ({
  selected,
  slots: {
    suffix: () =>
      selected
        ? h("span", { class: "lucide-check size-4 text-ink-gray-6" })
        : null,
  },
});

/**
 * The signed-in agent's availability as menu rows: the bare row, and a row whose submenu picks a status.
 * There an away status opens a second submenu for how long it lasts; `openCustomTimer` is its date and time row.
 */
export function useAvailabilityMenu(openCustomTimer?: () => void) {
  const agentStatusStore = useAgentStatusStore();

  // The menu sizes icons to 16px; the dot is centred in that box so labels line up.
  const statusDot = (status: string) => () =>
    h("span", { class: "flex items-center justify-center" }, [
      h("span", {
        class: [
          "size-2.5 shrink-0 rounded-full",
          agentStatusStore.statusColor(status),
        ],
      }),
    ]);

  const availabilityRow = computed(() => ({
    label: agentStatusStore.myStatus
      ? __(agentStatusStore.myStatus)
      : __("Set status"),
    icon: statusDot(agentStatusStore.myStatus),
  }));

  function setStatusFor(status: string, timer: ExpiryPreset) {
    // the server gives a new status sent without a timer its default one, so Never clears it in a second save
    if (timer.never) agentStatusStore.setMyStatus(status);
    if (status === agentStatusStore.myStatus) {
      agentStatusStore.applyExpiryPreset(timer);
    } else {
      agentStatusStore.setMyStatus(status, { timer });
    }
  }

  function durationRows(status: string) {
    const isCurrent = status === agentStatusStore.myStatus;
    const row = (preset: ExpiryPreset) => ({
      label: preset.label,
      ...checked(isCurrent && agentStatusStore.isExpiryPresetActive(preset)),
      onClick: () => setStatusFor(status, preset),
    });
    const custom = {
      label: __("Custom"),
      icon: "lucide-calendar",
      onClick: () => {
        agentStatusStore.setMyStatus(status);
        openCustomTimer?.();
      },
    };
    return [
      { group: "", hideLabel: true, options: expiryPresets().map(row) },
      ...(openCustomTimer
        ? [{ group: "", hideLabel: true, options: [custom] }]
        : []),
    ];
  }

  function statusRow(status: string) {
    const base = {
      label: __(status),
      icon: statusDot(status),
      selected: status === agentStatusStore.myStatus,
    };
    return agentStatusStore.statusCanExpire(status)
      ? { ...base, submenu: durationRows(status) }
      : {
          ...base,
          ...checked(base.selected),
          onClick: () => agentStatusStore.setMyStatus(status),
        };
  }

  // the row reads the status and, muted beside it, when it clears
  function statusWithExpiry() {
    const until = expiryLabel(agentStatusStore.myStatusExpiresOn);
    return h("div", { class: "flex min-w-0 items-baseline gap-2" }, [
      h("span", { class: "truncate" }, availabilityRow.value.label),
      until
        ? h(
            "span",
            { class: "shrink-0 text-sm text-ink-gray-5" },
            __("until {0}", [until])
          )
        : null,
    ]);
  }

  const availabilityMenuItem = computed(() => ({
    ...availabilityRow.value,
    slots: { label: statusWithExpiry },
    submenu: agentStatusStore.statusOptions.map(statusRow),
  }));

  return { availabilityRow, availabilityMenuItem };
}
