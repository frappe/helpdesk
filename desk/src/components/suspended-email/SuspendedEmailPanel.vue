<template>
  <aside
    class="flex min-h-0 flex-col bg-surface-base"
    :aria-label="__('Email')"
  >
    <!-- the outer buttons pull out so their icons line up with the text below -->
    <div class="flex h-12 shrink-0 items-center gap-1 border-b px-7">
      <Button
        class="-ms-2"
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
        v-if="canManage"
        class="ms-auto lg:-me-2"
        variant="ghost"
        theme="red"
        icon="lucide-trash-2"
        :label="__('Delete')"
        :tooltip="__('Delete')"
        @click="emit('remove')"
      />
      <!-- beside the list an email is always open, so only a phone closes it -->
      <Button
        class="-me-2 lg:hidden"
        :class="{ 'ms-auto': !canManage }"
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
      :unblocking="unblocking"
      :blocked-at="blockedAt"
      :can-manage="canManage"
      @recover="emit('recover')"
      @block="emit('block')"
      @unblock="emit('unblock')"
    />
  </aside>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Button } from "frappe-ui";
import SuspendedEmailContent from "./SuspendedEmailContent.vue";

defineProps<{
  name: string;
  index: number;
  total: number;
  recovering: boolean;
  unblocking: boolean;
  blockedAt: number;
  canManage: boolean;
}>();
const emit = defineEmits<{
  move: [step: number];
  remove: [];
  recover: [];
  block: [];
  unblock: [];
  close: [];
}>();
</script>
