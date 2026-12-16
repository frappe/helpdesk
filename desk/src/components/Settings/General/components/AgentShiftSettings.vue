<template>
  <div>
    <h2 class="text-base-semibold text-ink-gray-9">
      {{ __("Agent shift settings") }}
    </h2>
    <!-- the row layout of the other General switches, e.g. Workflow Settings -->
    <div class="mt-6 flex items-center justify-between gap-4">
      <div class="flex flex-col gap-1">
        <span class="text-base-medium text-ink-gray-8">
          {{ __("Enable agent shifts") }}
        </span>
        <span class="text-p-sm text-ink-gray-6">
          {{
            __(
              "Assign tickets to agents on shift first, preferring agents who work when the ticket is due. At shift end, a ticket due before its agent is back moves to a teammate on shift. Agents with no working hours get tickets at any time."
            )
          }}
        </span>
      </div>
      <Switch
        v-model="shiftsOn"
        class="shrink-0"
        :aria-label="__('Enable agent shifts')"
        :disabled="shiftsEnabled.data == null"
      />
    </div>
    <ConfirmDialog
      v-model="confirmingOff"
      :title="__('Turn off agent shifts')"
      :message="
        __(
          'Tickets will be assigned without agent working hours, and the shift-end job stops.'
        )
      "
      :on-confirm="() => saveShifts(false)"
    />
  </div>
</template>

<script setup lang="ts">
import { call, createResource, Switch, toast } from "frappe-ui";
import { computed, ref } from "vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { __ } from "@/translation";

const shiftsEnabled = createResource({
  url: "frappe.client.get_single_value",
  params: { doctype: "HD Settings", field: "enable_agent_shifts" },
  auto: true,
});
const confirmingOff = ref(false);
// Turning off stops assignment by shift, so it waits for the confirmation.
const shiftsOn = computed({
  get: () => Boolean(shiftsEnabled.data),
  set(on: boolean) {
    if (on) saveShifts(true);
    else confirmingOff.value = true;
  },
});

async function saveShifts(on: boolean) {
  confirmingOff.value = false;
  try {
    await call("frappe.client.set_value", {
      doctype: "HD Settings",
      name: "HD Settings",
      fieldname: "enable_agent_shifts",
      value: on ? 1 : 0,
    });
    shiftsEnabled.setData(on ? 1 : 0);
  } catch (error) {
    toast.error(error?.messages?.[0] || __("Could not save the setting."));
  }
}
</script>
