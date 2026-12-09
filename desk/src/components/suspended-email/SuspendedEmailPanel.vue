<template>
  <aside
    class="flex min-h-0 flex-col bg-surface-base"
    :aria-label="__('Email')"
  >
    <div class="flex h-12 shrink-0 items-center gap-1 border-b px-3">
      <Button
        variant="ghost"
        icon="lucide-chevron-up"
        :label="__('Previous email')"
        :tooltip="__('Previous email')"
        :disabled="index <= 0"
        @click="emit('move', -1)"
      />
      <Button
        variant="ghost"
        icon="lucide-chevron-down"
        :label="__('Next email')"
        :tooltip="__('Next email')"
        :disabled="index < 0 || index >= total - 1"
        @click="emit('move', 1)"
      />
      <span v-if="index >= 0" class="ms-1 text-sm tabular-nums text-ink-gray-5">
        {{ __("{0} of {1}", [index + 1, total]) }}
      </span>
      <Button
        class="ms-auto"
        variant="ghost"
        theme="red"
        icon="lucide-trash-2"
        :label="__('Delete permanently')"
        :tooltip="__('Delete permanently')"
        @click="emit('remove')"
      />
      <Button
        variant="ghost"
        :label="__('Recover as ticket')"
        :tooltip="__('Recover as ticket')"
        :loading="recovering"
        @click="emit('recover')"
      >
        <template #icon><RecoverTicketIcon class="size-4" /></template>
      </Button>
      <!-- beside the list an email is always open, so only a phone closes it -->
      <Button
        class="lg:hidden"
        variant="ghost"
        icon="lucide-x"
        :label="__('Close')"
        :tooltip="__('Close')"
        @click="emit('close')"
      />
    </div>
    <!-- Keyed by mail, so each one loads on its own and starts at its top -->
    <SuspendedEmailContent
      :key="name"
      :name="name"
      :recovering="recovering"
      :blocked-at="blockedAt"
      @recover="emit('recover')"
      @block="emit('block')"
    />
  </aside>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { RecoverTicketIcon } from "@/components/icons";
import { Button } from "frappe-ui";
import SuspendedEmailContent from "./SuspendedEmailContent.vue";

defineProps<{
  name: string;
  index: number;
  total: number;
  recovering: boolean;
  blockedAt: number;
}>();
const emit = defineEmits<{
  move: [step: number];
  remove: [];
  recover: [];
  block: [];
  close: [];
}>();
</script>
