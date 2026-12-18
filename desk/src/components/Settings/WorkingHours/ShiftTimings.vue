<template>
  <section
    class="flex min-w-0 flex-col gap-3 rounded-6 border border-outline-gray-2 p-4"
    :aria-label="__('Shift timings')"
  >
    <h2 class="text-base-medium text-ink-gray-8">
      {{ __("Shift timings") }}
    </h2>
    <!-- below 36rem the bars scroll sideways; the day names stay in place.
         pb-1 holds the last day name's -my-1, so the box never scrolls up and down -->
    <div ref="scroller" class="overflow-x-auto">
      <div ref="chart" class="flex min-w-[36rem] flex-col gap-1.5 pb-1 pt-0.5">
        <div class="relative ms-12 h-4 text-xs text-ink-gray-5">
          <span
            v-for="hour in TICKS"
            :key="hour"
            class="absolute top-0"
            :style="{ left: `${(hour / 24) * 100}%` }"
          >
            {{ String(hour).padStart(2, "0") }}:00
          </span>
        </div>
        <div
          v-for="day in days"
          :key="day.name"
          class="flex items-center gap-2"
          :data-day="day.name"
        >
          <span
            class="sticky start-0 z-10 -my-1 -me-2 flex w-12 shrink-0 items-center self-stretch bg-surface-elevation-2 py-1 pe-2 text-sm text-ink-gray-7"
          >
            {{ day.name.slice(0, 3) }}
          </span>
          <div
            class="relative flex-1 rounded-4 bg-surface-gray-1"
            :style="{ height: `${day.height}px` }"
          >
            <Tooltip v-for="bar in day.bars" :key="bar.name" :text="bar.text">
              <button
                type="button"
                class="absolute flex min-w-0 items-center whitespace-nowrap rounded-3 border px-2 text-xs font-medium hover:brightness-95"
                :class="colorClass(bar.color)"
                :style="bar.style"
                :aria-label="bar.text"
                @click="emit('open', bar.name)"
              >
                <span class="truncate">{{ bar.text }}</span>
              </button>
            </Tooltip>
            <div
              v-if="day.index === now.dayIndex"
              class="pointer-events-none absolute -bottom-1 -top-1 w-px rounded-full bg-surface-red-6"
              :style="{ left: `${(now.minutes / MINUTES_IN_DAY) * 100}%` }"
              :aria-label="__('Now')"
            />
          </div>
        </div>
      </div>
    </div>
    <!-- under the chart, lined up with the bars; it wraps on narrow screens -->
    <ul
      class="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-gray-7 sm:ms-12"
      :aria-label="__('Legend')"
    >
      <li
        v-for="record in records"
        :key="record.name"
        class="inline-flex min-w-0 items-center gap-1.5"
        data-legend
      >
        <span
          class="size-2.5 shrink-0 rounded-full"
          :class="dotClass(record.color)"
        />
        <span class="break-words">{{ record.name }}</span>
        <span v-if="agents" class="shrink-0 text-ink-gray-5">
          · {{ agentCount(record.name) }}
        </span>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watchEffect } from "vue";
import { useElementSize } from "@vueuse/core";
import { Tooltip } from "frappe-ui";
import { __ } from "@/translation";
import {
  colorClass,
  dotClass,
  formatMinutes,
  MINUTES_IN_DAY,
  rowSpan,
  useWeekNow,
  WEEKDAYS,
  type AgentHours,
  type WorkingHoursRecord,
} from "./workingHours";

const props = defineProps<{
  records: WorkingHoursRecord[];
  // agents per record name; when given, the legend counts them
  agents?: Record<string, AgentHours[]>;
}>();
const emit = defineEmits<{ open: [name: string] }>();

const TICKS = [0, 4, 8, 12, 16, 20];

const agentCount = (record: string) => {
  const count = props.agents?.[record]?.length ?? 0;
  return count === 1 ? __("1 agent") : __("{0} agents", [String(count)]);
};
// 28px bars on a 36px lane pitch: frappe-ui's control height, an easier hover target.
const LANE_HEIGHT = 36;
const BAR_HEIGHT = 28;
const BAR_INSET = (LANE_HEIGHT - BAR_HEIGHT) / 2;
const DAY_LABEL_WIDTH = 48;

const chart = ref<HTMLElement>();
const scroller = ref<HTMLElement>();
const { width: chartWidth } = useElementSize(chart);
const trackWidth = computed(() => chartWidth.value - DAY_LABEL_WIDTH);

const now = useWeekNow();

const days = computed(() =>
  WEEKDAYS.map((name, index) => {
    const shifts = shiftsOn(name);
    const lanes = Math.max(1, ...shifts.map((shift) => shift.lane + 1));
    const height = lanes * LANE_HEIGHT;
    return {
      name,
      index,
      height,
      bars: shifts.map(toBar),
    };
  })
);

/** The day's shifts; each takes the first lane free at its start. The label stays in the bar and is cut off when it does not fit. */
function shiftsOn(day: string) {
  const shifts = props.records
    .map((record) => {
      const row = record.hours.find((item) => item.workday === day);
      if (!row) return null;
      const [start, end] = rowSpan(row);
      const text = `${record.name} · ${formatMinutes(start)}–${formatMinutes(
        end
      )}`;
      return {
        name: record.name,
        color: record.color,
        start,
        end,
        text,
        lane: 0,
      };
    })
    .filter((shift) => shift !== null)
    .sort((first, second) => first.start - second.start);
  const laneEnds: number[] = [];
  for (const shift of shifts) {
    const free = laneEnds.findIndex((end) => end <= shift.start);
    shift.lane = free === -1 ? laneEnds.length : free;
    laneEnds[shift.lane] = shift.end;
  }
  return shifts;
}

function toBar(shift: ReturnType<typeof shiftsOn>[number]) {
  const left = shift.start / MINUTES_IN_DAY;
  const width = (shift.end - shift.start) / MINUTES_IN_DAY;
  const top = BAR_INSET + shift.lane * LANE_HEIGHT;
  return {
    name: shift.name,
    color: shift.color,
    text: shift.text,
    style: {
      left: `${left * 100}%`,
      width: `calc(${width * 100}% - 2px)`,
      top: `${top}px`,
      height: `${BAR_HEIGHT}px`,
    },
  };
}

// On a narrow screen the chart opens, once, at the hour of the earliest shift.
const firstStart = computed(() =>
  Math.min(
    ...props.records.flatMap((record) =>
      record.hours.map((row) => rowSpan(row)[0])
    )
  )
);
let scrolled = false;
watchEffect(
  () => {
    if (scrolled || !scroller.value || trackWidth.value <= 0) return;
    if (!Number.isFinite(firstStart.value)) return;
    scrolled = true;
    const hour = Math.floor(firstStart.value / 60) * 60;
    scroller.value.scrollLeft = (hour / MINUTES_IN_DAY) * trackWidth.value;
  },
  { flush: "post" }
);
</script>
