import { IndicatorIcon } from "@/components/icons";
import { useAgentStatusStore } from "@/stores/agentStatus";
import {
  expiryLabel,
  expiryPresets,
  type ExpiryPreset,
} from "@/stores/statusExpiry";
import { parseColor } from "@/stores/ticketStatus";
import { __ } from "@/translation";
import { computed, h } from "vue";

/**
 * The signed-in agent's availability as menu rows: the bare row, and a row whose submenu picks a status.
 * There an away status opens a second submenu for how long it lasts; `openCustomTimer` is its date and time row.
 */
export function useAvailabilityMenu(openCustomTimer?: () => void) {
  const agentStatusStore = useAgentStatusStore();

  const availabilityRow = { label: __("Status"), icon: "lucide-circle-dot" };

  const availabilityMenuItem = computed(() => ({
    ...availabilityRow,
    submenu: agentStatusStore.statusOptions.map(statusRow),
  }));

  return { availabilityRow, availabilityMenuItem };

  function statusRow(status: string) {
    const isCurrent = status === agentStatusStore.myStatus;
    const row = {
      label: __(status),
      description: isCurrent ? clearsAt() : "",
      icon: statusDot(status),
      ...checked(isCurrent),
    };
    return agentStatusStore.statusCanExpire(status)
      ? { ...row, submenu: durationRows(status) }
      : { ...row, onClick: () => agentStatusStore.setMyStatus(status) };
  }

  function clearsAt() {
    const time = expiryLabel(agentStatusStore.myStatusExpiresOn);
    return time && __("Until {0}", [time]);
  }

  function durationRows(status: string) {
    const presets = expiryPresets().map((preset) => presetRow(status, preset));
    const presetGroup = {
      group: __("Presets"),
      hideLabel: true,
      options: presets,
    };
    if (!openCustomTimer) return [presetGroup];
    return [
      presetGroup,
      { group: __("Custom"), hideLabel: true, options: [customRow(status)] },
    ];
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
    // as in the Set status dialog, a timer no preset made reads as custom
    const isPicked =
      status === agentStatusStore.myStatus &&
      !expiryPresets().some(agentStatusStore.isExpiryPresetActive);
    return {
      label: __("Custom"),
      icon: "lucide-calendar",
      ...checked(isPicked),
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

  function statusDot(status: string) {
    const color = parseColor(agentStatusStore.getStatus(status)?.color);
    return () => h(IndicatorIcon, { class: ["status-dot", color] });
  }
}

// `selected` only shades the row; the check goes in its suffix, in place of a submenu's arrow
function checked(selected: boolean) {
  const check = () =>
    h("span", { class: "lucide-check size-4 text-ink-gray-6" });
  return { selected, slots: { suffix: () => (selected ? check() : null) } };
}
