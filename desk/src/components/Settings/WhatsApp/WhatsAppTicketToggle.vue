<template>
  <Checkbox
    v-model="createTickets"
    class="mt-2"
    :label="__('Create tickets')"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import type { AccountController } from "@whatsapp/ui";
import { Checkbox } from "frappe-ui";
import { computed, onMounted } from "vue";

const props = defineProps<{ controller: AccountController }>();

// appending to HD Ticket is what makes an account's incoming messages tickets
const createTickets = computed({
  get: () => props.controller.doc.append_to === "HD Ticket",
  set: (on: boolean) => props.controller.setAppendTo(on ? "HD Ticket" : null),
});

onMounted(() => {
  if (props.controller.isNew) createTickets.value = true;
});
</script>
