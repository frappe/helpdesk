<template>
  <!-- grows from 0fr so the surrounding panel eases to its new height -->
  <Transition
    enter-active-class="transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none [&>*]:overflow-hidden"
    enter-from-class="!grid-rows-[0fr] opacity-0"
    leave-active-class="transition-[grid-template-rows,opacity] duration-200 ease-in motion-reduce:transition-none [&>*]:overflow-hidden"
    leave-to-class="!grid-rows-[0fr] opacity-0"
  >
    <div v-if="show" class="grid grid-rows-[1fr]">
      <div class="min-h-0 min-w-0">
        <slot />
      </div>
    </div>
  </Transition>
</template>

<script setup lang="ts">
defineProps<{ show: boolean }>();
</script>
