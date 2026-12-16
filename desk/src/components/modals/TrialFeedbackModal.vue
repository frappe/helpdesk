<template>
  <Dialog v-model:open="open" bare>
    <TrialFeedbackForm
      @submit="(data) => capture('trial_feedback', { data })"
      @close="open = false"
    />
  </Dialog>
</template>

<script setup lang="ts">
import { capture } from "@/telemetry";
import { Dialog } from "frappe-ui";
import TrialFeedbackForm from "./TrialFeedbackForm.vue";

const open = defineModel<boolean>({ default: false });
</script>
