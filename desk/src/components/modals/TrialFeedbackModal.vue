<template>
  <Dialog v-model:open="open" bare>
    <TrialFeedbackForm :submit="submit" @close="open = false" />
  </Dialog>
</template>

<script setup lang="ts">
import { capture } from "@/telemetry";
import { call, Dialog } from "frappe-ui";
import TrialFeedbackForm, { type TrialFeedback } from "./TrialFeedbackForm.vue";

const open = defineModel<boolean>({ default: false });

// Reaches Frappe even with telemetry off; Pulse only gets a copy
function submit(feedback: TrialFeedback): Promise<void> {
  capture("trial_feedback", { data: { ...feedback } });
  return call(
    "frappe.integrations.frappe_providers.trial_feedback.submit_trial_feedback",
    { ...feedback, app: "helpdesk" }
  );
}
</script>
