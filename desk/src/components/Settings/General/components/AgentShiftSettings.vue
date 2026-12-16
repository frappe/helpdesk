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
              "Assign tickets only to agents on shift, and hand them over when a shift ends."
            )
          }}
        </span>
      </div>
      <Switch
        v-model="shiftsOn"
        class="shrink-0"
        :aria-label="__('Enable agent shifts')"
        :disabled="enabled == null"
      />
    </div>
    <ConfirmDialog
      v-model="confirmingOff"
      :title="__('Disable agent shifts')"
      :message="
        __(
          'New tickets can go to agents who are off shift, and open tickets are no longer handed over when a shift ends.'
        )
      "
      :on-confirm="() => saveShifts(false)"
    />
  </div>
</template>

<script setup lang="ts">
import { call, Switch, toast } from "frappe-ui";
import { computed, ref } from "vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { __ } from "@/translation";

// HD Settings › enable_agent_shifts, as General loaded it; null until then.
const enabled = defineModel<number | null>({ required: true });
const confirmingOff = ref(false);
// Turning off stops assignment by shift, so it waits for the confirmation.
const shiftsOn = computed({
  get: () => Boolean(enabled.value),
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
    enabled.value = on ? 1 : 0;
  } catch (error) {
    toast.error(error?.messages?.[0] || __("Could not save the setting."));
  }
}
</script>
