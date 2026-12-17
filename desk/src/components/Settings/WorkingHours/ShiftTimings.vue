<template>
  <section
    class="flex min-w-0 flex-col gap-3 rounded-6 border border-outline-gray-2 p-4"
    :aria-label="__('Shift timings')"
  >
    <div class="flex items-center gap-4">
      <h2 class="shrink-0 text-base-medium text-ink-gray-8">
        {{ __("Shift timings") }}
      </h2>
      <!-- one line, at most the right half on md+ (user ask); it scrolls sideways and fades at the cut edge -->
      <FadedScrollableDiv
        :key="records.length"
        orientation="horizontal"
        class="ms-auto flex min-w-0 gap-x-3.5 overflow-x-auto whitespace-nowrap text-sm text-ink-gray-7 [scrollbar-width:none] md:max-w-[50%]"
      >
        <span
          v-for="record in records"
          :key="record.name"
          class="inline-flex shrink-0 items-center gap-1.5"
          :title="agentNames(record.name)"
        >
          <span
            class="size-2.5 shrink-0 rounded-1"
            :class="dotClass(record.color)"
          />
          <span>{{ record.name }}</span>
          <span v-if="agents" class="text-ink-gray-5">
            · {{ agentCount(record.name) }}
          </span>
        </span>
      </FadedScrollableDiv>
    </div>
    <!-- below 36rem the bars scroll sideways; the day names stay in place -->
    <div ref="scroller" class="overflow-x-auto">
      <div ref="chart" class="flex min-w-[36rem] flex-col gap-1.5 pt-0.5">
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
            <button
              v-for="bar in day.bars"
              :key="bar.name"
              type="button"
              class="absolute flex min-w-0 items-center whitespace-nowrap rounded-3 border px-2 text-xs font-medium hover:brightness-95"
              :class="colorClass(bar.color)"
              :style="bar.style"
              :title="bar.fullText"
              :aria-label="bar.fullText"
              @click="emit('open', bar.name)"
            >
              <span
                v-if="bar.outside"
                class="absolute truncate text-ink-gray-8"
                :style="{ maxWidth: bar.maxWidth }"
                :class="
                  bar.outside === 'after'
                    ? 'start-full ms-1.5'
                    : 'end-full me-1.5'
                "
              >
                {{ bar.text }}
              </span>
              <span v-else class="truncate">{{ bar.text }}</span>
            </button>
            <div
              v-if="day.index === now.dayIndex"
              class="pointer-events-none absolute -bottom-1 -top-1 w-0.5 rounded-full bg-surface-gray-9"
              :style="{ left: `${(now.minutes / MINUTES_IN_DAY) * 100}%` }"
              :aria-label="__('Now')"
            />
          </div>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watchEffect } from "vue";
import { useElementSize, useNow } from "@vueuse/core";
import { dayjs } from "frappe-ui";
import { FadedScrollableDiv } from "@/components";
import { __ } from "@/translation";
import {
  colorClass,
  dotClass,
  formatMinutes,
  MINUTES_IN_DAY,
  rowSpan,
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
const agentNames = (record: string) =>
  props.agents?.[record]?.map((agent) => agent.agent_name).join(", ");
const LANE_HEIGHT = 22;
const SINGLE_LANE_HEIGHT = 44;
const DAY_LABEL_WIDTH = 48;
// Bar labels are text-xs medium; 4% covers its letter spacing, 16px the bar padding.
const canvas = document.createElement("canvas").getContext("2d")!;
canvas.font = `500 12px ${getComputedStyle(document.body).fontFamily}`;
const textWidth = (text: string) => canvas.measureText(text).width * 1.04 + 16;

const chart = ref<HTMLElement>();
const scroller = ref<HTMLElement>();
const { width: chartWidth } = useElementSize(chart);
const trackWidth = computed(() => chartWidth.value - DAY_LABEL_WIDTH);

const currentTime = useNow({ interval: 60_000 });
const now = computed(() => {
  const timezone = window.timezone?.system;
  const time = timezone
    ? dayjs(currentTime.value).tz(timezone)
    : dayjs(currentTime.value);
  return {
    dayIndex: (time.day() + 6) % 7,
    minutes: time.hour() * 60 + time.minute(),
  };
});

const days = computed(() =>
  WEEKDAYS.map((name, index) => {
    const shifts = shiftsOn(name);
    const lanes = Math.max(1, ...shifts.map((shift) => shift.lane + 1));
    const height = lanes === 1 ? SINGLE_LANE_HEIGHT : lanes * LANE_HEIGHT + 2;
    return {
      name,
      index,
      height,
      bars: shifts.map((shift) => toBar(shift, lanes)),
    };
  })
);

/** The day's shifts with their label place; each takes the first line that its bar and outside label fit. */
function shiftsOn(day: string) {
  const shifts = props.records
    .map((record) => {
      const row = record.hours.find((item) => item.workday === day);
      return row ? withLabel(record.name, record.color, ...rowSpan(row)) : null;
    })
    .filter((shift) => shift !== null)
    .sort((first, second) => first.from - second.from);
  const laneEnds: number[] = [];
  for (const shift of shifts) {
    const free = laneEnds.findIndex((end) => end <= shift.from);
    shift.lane = free === -1 ? laneEnds.length : free;
    laneEnds[shift.lane] = shift.to;
  }
  return shifts;
}

/** Full, then short text: in the bar, else after or before it where it fits, else cut off in the widest room. */
function withLabel(name: string, color: string, start: number, end: number) {
  const time = (minutes: number, length: number) =>
    formatMinutes(minutes).slice(0, length);
  const fullText = `${name} · ${time(start, 5)}–${time(end, 5)}`;
  const shortText = `${name} · ${time(start, 2)}–${time(end, 2)}`;
  const toMinutes = (pixels: number) =>
    (pixels / trackWidth.value) * MINUTES_IN_DAY;
  const barMinutes = end - start - toMinutes(2);
  const label = toMinutes(textWidth(fullText));
  const shift = {
    name,
    color,
    start,
    end,
    fullText,
    lane: 0,
    from: start,
    to: end,
    maxWidth: undefined as string | undefined,
  };
  if (label <= barMinutes) return { ...shift, text: fullText, outside: "" };
  if (toMinutes(textWidth(shortText)) <= barMinutes) {
    return { ...shift, text: shortText, outside: "" };
  }
  if (end + label <= MINUTES_IN_DAY) {
    return { ...shift, text: fullText, outside: "after", to: end + label };
  }
  if (start - label >= 0) {
    return { ...shift, text: fullText, outside: "before", from: start - label };
  }
  const short = toMinutes(textWidth(shortText));
  if (end + short <= MINUTES_IN_DAY) {
    return { ...shift, text: shortText, outside: "after", to: end + short };
  }
  if (start - short >= 0) {
    return {
      ...shift,
      text: shortText,
      outside: "before",
      from: start - short,
    };
  }
  // Nothing fits whole: cut the text where the room is widest; the title keeps it all.
  const room = Math.max(MINUTES_IN_DAY - end, start);
  if (barMinutes >= room) return { ...shift, text: shortText, outside: "" };
  const maxWidth = `${(room / MINUTES_IN_DAY) * trackWidth.value - 8}px`;
  return MINUTES_IN_DAY - end >= start
    ? {
        ...shift,
        text: fullText,
        outside: "after",
        to: MINUTES_IN_DAY,
        maxWidth,
      }
    : { ...shift, text: fullText, outside: "before", from: 0, maxWidth };
}

function toBar(shift: ReturnType<typeof shiftsOn>[number], lanes: number) {
  const left = shift.start / MINUTES_IN_DAY;
  const width = (shift.end - shift.start) / MINUTES_IN_DAY;
  const top = lanes === 1 ? 2 : 2 + shift.lane * LANE_HEIGHT;
  const height = lanes === 1 ? SINGLE_LANE_HEIGHT - 4 : LANE_HEIGHT - 2;
  return {
    name: shift.name,
    color: shift.color,
    fullText: shift.fullText,
    text: shift.text,
    outside: shift.outside,
    maxWidth: shift.maxWidth,
    style: {
      left: `${left * 100}%`,
      width: `calc(${width * 100}% - 2px)`,
      top: `${top}px`,
      height: `${height}px`,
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
