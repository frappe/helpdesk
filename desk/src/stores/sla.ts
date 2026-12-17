import { SlaValidationErrors } from "@/components/Settings/Sla/types";
import { __ } from "@/translation";
import type { HDServiceDay, HDSLAWorkingHours } from "@/types/doctypes";
import { validateConditions } from "@/utils";
import { toast } from "frappe-ui";
import { ref } from "vue";

export const slaData = ref({
  name: "",
  service_level: "",
  description: "",
  enabled: true,
  default_sla: false,
  rank: 0,
  apply_sla_for_resolution: true,
  priorities: [],
  holiday_list: "Default",
  default_priority: "",
  start_date: "",
  end_date: "",
  loading: false,
  working_hours: [] as Pick<HDSLAWorkingHours, "working_hours">[],
  default_ticket_status: "",
  reopen_ticket_status: "",
  condition: [],
  condition_json: [],
});

export const resetSlaData = () => {
  slaData.value = {
    name: "",
    service_level: "",
    description: "",
    enabled: true,
    default_sla: false,
    rank: 0,
    apply_sla_for_resolution: true,
    priorities: [],
    holiday_list: "Default",
    default_priority: "",
    start_date: "",
    end_date: "",
    loading: false,
    working_hours: [] as Pick<HDSLAWorkingHours, "working_hours">[],
    default_ticket_status: "",
    reopen_ticket_status: "",
    condition: [],
    condition_json: [],
  };
};

export const slaActiveScreen = ref<{
  screen: "list" | "view";
  data: Record<string, any> | null;
  fetchData: boolean;
}>({ screen: "list", data: null, fetchData: true });

export const slaDataErrors = ref<SlaValidationErrors>({
  service_level: "",
  description: "",
  enabled: "",
  default_sla: "",
  apply_sla_for_resolution: "",
  priorities: "",
  holiday_list: "",
  default_priority: "",
  start_date: "",
  end_date: "",
  working_hours: "",
  condition: "",
});

export const resetSlaDataErrors = () => {
  slaDataErrors.value = {
    service_level: "",
    description: "",
    enabled: "",
    default_sla: "",
    apply_sla_for_resolution: "",
    priorities: "",
    holiday_list: "",
    default_priority: "",
    start_date: "",
    end_date: "",
    working_hours: "",
    condition: "",
  };
};

type SlaField = keyof SlaValidationErrors;

export function validateSlaData(
  key?: SlaField,
  skipConditionCheck = false
): SlaValidationErrors {
  // one field's check keeps the other errors, so a late debounced check cannot hide them
  if (!key) resetSlaDataErrors();

  const validateField = (field: SlaField) => {
    if (key && field !== key) return;

    switch (field) {
      case "service_level":
        if (!slaData.value.service_level?.trim()) {
          slaDataErrors.value.service_level = __("SLA policy name is required.");
        } else {
          slaDataErrors.value.service_level = "";
        }
        break;
      case "priorities":
        if (
          !Array.isArray(slaData.value.priorities) ||
          slaData.value.priorities.length === 0
        ) {
          slaDataErrors.value.priorities = __("At least one priority is required.");
          slaDataErrors.value.default_priority = "";
        } else {
          const prioritiesError: string[] = [];
          slaData.value.priorities.forEach((priority, index) => {
            const priorityNum = index + 1;
            if (!priority.priority?.trim()) {
              prioritiesError.push(
                `Priority ${priorityNum}: Priority name is required.`
              );
            }
            if (!priority.response_time || priority.response_time == 0) {
              prioritiesError.push(
                `Priority ${priorityNum}: Response time is required.`
              );
            }
            if (Boolean(slaData.value.apply_sla_for_resolution)) {
              if (!priority.resolution_time || priority.resolution_time == 0) {
                prioritiesError.push(
                  `Priority ${priorityNum}: Resolution time is required.`
                );
              }
            }
            if (
              priority.response_time > priority.resolution_time &&
              Boolean(slaData.value.apply_sla_for_resolution)
            ) {
              prioritiesError.push(
                `Priority ${priorityNum}: Response time cannot be greater than resolution time.`
              );
            }
          });

          // Check for duplicate priorities
          const priorityNames = slaData.value.priorities
            .map((p) => p.priority?.trim().toLowerCase())
            .filter(Boolean);
          const uniquePriorities = new Set(priorityNames);

          if (priorityNames.length !== uniquePriorities.size) {
            prioritiesError.push("Priorities must be unique");
          }

          if (prioritiesError.length > 0) {
            slaDataErrors.value.priorities = prioritiesError.join(", ");
          } else {
            slaDataErrors.value.priorities = "";
          }

          const hasDefaultPriority = slaData.value.priorities.some((p) =>
            Boolean(p.default_priority)
          );
          if (!hasDefaultPriority) {
            slaDataErrors.value.default_priority =
              "Default priority is required";
          } else {
            slaDataErrors.value.default_priority = "";
          }
        }
        break;
      case "holiday_list":
        if (!slaData.value.holiday_list) {
          slaDataErrors.value.holiday_list = "Holiday list is required.";
        } else {
          slaDataErrors.value.holiday_list = "";
        }
        break;
      case "start_date":
      case "end_date": {
        // either date's change can fix both errors
        const invalid =
          new Date(slaData.value.end_date) < new Date(slaData.value.start_date);
        slaDataErrors.value.start_date = invalid
          ? "Start date cannot be after end date."
          : "";
        slaDataErrors.value.end_date = invalid
          ? "End date cannot be before start date."
          : "";
        break;
      }
      case "condition":
        if (skipConditionCheck) {
          break;
        }
        if (
          slaData.value.condition_json.length > 0 &&
          !validateConditions(slaData.value.condition_json)
        ) {
          slaDataErrors.value.condition = "Valid conditions are required.";
        } else {
          slaDataErrors.value.condition = "";
        }
        break;
      case "working_hours":
        slaDataErrors.value.working_hours = slaData.value.working_hours?.length
          ? ""
          : __("Select at least one working hours.");
        break;

      default:
        break;
    }
  };

  if (key) {
    validateField(key);
  } else {
    (Object.keys(slaDataErrors.value) as SlaField[]).forEach(validateField);
  }

  return slaDataErrors.value;
}

/** Copies a workday's hours and break to every other workday in the list, then toasts. */
export function applyToAllWorkdays(
  days: Partial<HDServiceDay>[],
  source: Partial<HDServiceDay>
) {
  const { start_time, end_time, break_start, break_end } = source;
  for (const day of days) {
    if (day.workday === source.workday) continue;
    Object.assign(day, { start_time, end_time, break_start, break_end });
  }
  toast.success(__("Hours applied to {0} workdays.", [String(days.length)]));
}

/** Why a workday's break is invalid, or "" when it is valid or there is none. */
export function getBreakError(
  day: Partial<
    Pick<HDServiceDay, "start_time" | "end_time" | "break_start" | "break_end">
  >
): string {
  if (!day.break_start && !day.break_end) return "";
  if (!day.break_start || !day.break_end) {
    return __("Set both break start and break end, or neither.");
  }
  const [start, breakStart, breakEnd] = [
    day.start_time,
    day.break_start,
    day.break_end,
  ].map(toMinutes);
  const end = toEndMinutes(day.end_time);
  if (breakEnd <= breakStart) return __("Break end must be after break start.");
  if (breakStart <= start || breakEnd >= end) {
    return __("Break must be within working hours.");
  }
  return "";
}

/** Minutes since midnight for an end time: 00:00 ends the day, since a row never crosses midnight. */
export function toEndMinutes(time?: string | null): number {
  return toMinutes(time) || 24 * 60;
}

/** Minutes since midnight for an "H:MM" or "H:MM:SS" time, seconds as a fraction. */
export function toMinutes(time?: string | null): number {
  const [hours, minutes, seconds] = (time || "").split(":").map(Number);
  return (hours || 0) * 60 + (minutes || 0) + (seconds || 0) / 60;
}
