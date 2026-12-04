<template>
  <Checkbox
    v-model="createTickets"
    class="mt-2"
    :label="__('Create tickets')"
  />
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { useAppendToggle, type AccountController } from "@whatsapp/ui";
import { Checkbox } from "frappe-ui";
import { onMounted } from "vue";

const props = defineProps<{ controller: AccountController }>();

// an HD Ticket append action is what makes an account's incoming messages tickets
const createTickets = useAppendToggle(props.controller, {
  append_to: "HD Ticket",
  trigger_on: "Incoming",
});

onMounted(() => {
  if (props.controller.isNew) createTickets.value = true;
});
</script>
