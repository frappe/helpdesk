<template>
  <svg
    viewBox="0 0 16 16"
    fill="none"
    stroke="currentColor"
    class="size-4 shrink-0"
    :class="isFinding ? 'text-ink-gray-5' : 'text-ink-amber-6'"
    aria-hidden="true"
  >
    <circle
      cx="8"
      cy="8"
      r="6.25"
      stroke-width="1.5"
      :stroke-dasharray="isFinding ? '2.4 2.51' : undefined"
      :class="
        isFinding &&
        'origin-center animate-[spin_6s_linear_infinite] motion-reduce:animate-none'
      "
    />
    <circle
      v-if="!isFinding"
      cx="8"
      cy="8"
      r="2"
      stroke-width="4"
      :stroke-dasharray="`${
        fractionRead * PIE_CIRCUMFERENCE
      } ${PIE_CIRCUMFERENCE}`"
      transform="rotate(-90 8 8)"
      class="transition-[stroke-dasharray] duration-500 ease-out motion-reduce:transition-none"
    />
  </svg>
</template>

<script setup lang="ts">
// frappe-ui has no circular progress, so this small mark fills like a pie
defineProps<{ fractionRead: number; isFinding: boolean }>();

const PIE_CIRCUMFERENCE = 2 * Math.PI * 2;
</script>
