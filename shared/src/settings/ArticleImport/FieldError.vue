<template>
  <!-- Sits outside TextInput: its error prop rebuilds the input, which loses focus. -->
  <Transition v-bind="FOLD">
    <div v-if="message" class="grid grid-rows-[1fr]">
      <p role="alert" class="overflow-hidden text-p-sm text-ink-red-5">
        <span class="block pt-1.5">{{ message }}</span>
      </p>
    </div>
  </Transition>
</template>

<script setup lang="ts">
import { FOLD } from "./articleImport";

defineProps<{ message?: string }>();
</script>
