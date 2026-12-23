<template>
  <section
    class="flex flex-col items-center justify-center gap-5 px-6 py-8 text-center"
    role="status"
    @mouseenter="paused = true"
    @mouseleave="paused = false"
  >
    <div class="relative grid size-14 place-items-center">
      <span class="ring absolute inset-0 rounded-full" />
      <span
        v-for="n in 10"
        :key="n"
        class="spark absolute left-1/2 top-1/2 size-1 rounded-full bg-surface-gray-7"
        :style="{ '--a': `${n * 36}deg` }"
      />
      <svg viewBox="0 0 56 56" class="relative size-14" aria-hidden="true">
        <circle class="check-circle" cx="28" cy="28" r="26" pathLength="1" />
        <path class="check-mark" d="M18 28.5l6.5 6.5L38 21.5" pathLength="1" />
      </svg>
    </div>

    <div class="rise flex flex-col gap-1.5" style="--d: 0">
      <h3 class="text-2xl-semibold text-ink-gray-9">
        {{ __("Thanks, that helps") }}
      </h3>
      <p class="text-p-base text-ink-gray-6">
        {{
          isContactRequested
            ? __("Someone from Frappe will reach out about plans.")
            : __("The Helpdesk team reads every note.")
        }}
      </p>
    </div>

    <div
      v-if="reasons.length"
      class="flex max-w-sm flex-wrap justify-center gap-1.5"
    >
      <Badge
        v-for="(reason, i) in reasons"
        :key="reason"
        class="rise"
        :style="{ '--d': i + 1 }"
        theme="gray"
        size="md"
        :label="reason"
      />
    </div>

    <Button
      class="rise"
      :style="{ '--d': reasons.length + 1 }"
      :label="__('Done')"
      @click="emit('close')"
    />

    <span
      class="countdown"
      :class="{ 'is-paused': paused }"
      @animationend="emit('close')"
    />
  </section>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { Badge, Button } from "frappe-ui";
import { ref } from "vue";

defineProps<{ reasons: string[]; isContactRequested?: boolean }>();
const emit = defineEmits<{ close: [] }>();

const paused = ref(false);
</script>

<style scoped>
.check-circle,
.check-mark {
  fill: none;
  stroke: var(--ink-gray-8);
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
}
.check-circle {
  stroke-width: 2;
  stroke: var(--outline-gray-3);
  animation: draw 420ms cubic-bezier(0.65, 0, 0.35, 1) 120ms forwards;
}
.check-mark {
  stroke-width: 3;
  animation: draw 280ms cubic-bezier(0.65, 0, 0.35, 1) 460ms forwards;
}
.ring {
  border: 1.5px solid var(--outline-gray-3);
  opacity: 0;
  animation: ripple 700ms ease-out 520ms;
}
.spark {
  margin: -2px 0 0 -2px;
  opacity: 0;
  animation: spark 620ms cubic-bezier(0.2, 0.8, 0.2, 1) 520ms;
}

.rise {
  animation: rise 320ms cubic-bezier(0.2, 0.8, 0.2, 1) both;
  animation-delay: calc(var(--d) * 50ms + 560ms);
}

.countdown {
  position: absolute;
  inset: auto 0 0 0;
  height: 2px;
  background: var(--outline-gray-3);
  transform-origin: left;
  animation: countdown 5000ms linear 600ms both;
}
.countdown.is-paused {
  animation-play-state: paused;
}

@keyframes rise {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
}
@keyframes draw {
  to {
    stroke-dashoffset: 0;
  }
}
@keyframes ripple {
  from {
    opacity: 0.8;
    transform: scale(1);
  }
  to {
    opacity: 0;
    transform: scale(1.7);
  }
}
@keyframes spark {
  0% {
    opacity: 1;
    transform: rotate(var(--a)) translateY(0) scale(1);
  }
  100% {
    opacity: 0;
    transform: rotate(var(--a)) translateY(-40px) scale(0.4);
  }
}
@keyframes countdown {
  from {
    transform: scaleX(1);
  }
  to {
    transform: scaleX(0);
  }
}

@media (prefers-reduced-motion: reduce) {
  .rise,
  .ring,
  .spark,
  .countdown {
    animation: none;
  }
  .check-circle,
  .check-mark {
    animation: none;
    stroke-dashoffset: 0;
  }
}
</style>
