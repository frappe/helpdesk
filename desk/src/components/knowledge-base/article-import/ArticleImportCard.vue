<template>
  <div class="grid grid-rows-[1fr]">
    <div class="min-h-0 overflow-hidden">
      <section
        :aria-label="__('Article import')"
        class="mx-3 mb-4 rounded-5 border border-outline-gray-2 text-base sm:mx-5"
      >
        <ImportResult
          v-if="hasEnded"
          :current="current"
          :on-sync="onSync"
          :on-resume="onResume"
          @dismiss="emit('dismiss')"
          @changed="emit('changed')"
        />
        <div v-else class="flex h-11 items-center gap-2.5 pe-2 ps-3">
          <ImportRing
            :fraction-read="fractionRead"
            :is-finding="shownPhase === PHASE.find"
          />
          <span class="max-w-[40%] truncate text-ink-gray-8 max-sm:hidden">
            {{ displayUrl(current.url ?? "") }}
          </span>
          <span class="block min-w-0 flex-1 overflow-hidden">
            <Transition
              mode="out-in"
              enter-active-class="transition-[opacity,transform] duration-150 ease-out motion-reduce:transition-none"
              leave-active-class="transition-[opacity,transform] duration-100 ease-out motion-reduce:transition-none"
              enter-from-class="translate-y-1 opacity-0"
              leave-to-class="-translate-y-1 opacity-0"
            >
              <span :key="phaseText" class="block truncate text-ink-gray-5">
                {{ phaseText }}
              </span>
            </Transition>
          </span>
          <span class="shrink-0 tabular-nums text-ink-gray-6">
            {{ summaryText }}
          </span>
          <Button
            variant="ghost"
            :icon="isExpanded ? 'lucide-chevron-up' : 'lucide-chevron-down'"
            :aria-label="isExpanded ? __('Hide steps') : __('Show steps')"
            :aria-expanded="isExpanded"
            @click="isExpanded = !isExpanded"
          />
        </div>
        <div
          class="grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none"
          :class="isShowingSteps ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'"
          :inert="!isShowingSteps"
        >
          <div class="min-h-0 overflow-hidden">
            <div class="pe-4 ps-3">
              <ImportPhases :shown-phase="shownPhase" />
            </div>
            <div
              class="mt-2 flex h-11 items-center justify-between gap-3 border-t border-outline-gray-1 pe-2 ps-3"
            >
              <span class="tabular-nums text-ink-gray-6">
                {{ pageCountText }}
              </span>
              <Button
                v-if="shownPhase < PHASE.draft"
                icon-left="lucide-pause"
                :label="__('Pause')"
                :loading="isPausing"
                @click="pause"
              />
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { displayUrl } from "@helpdesk/shared/settings/ArticleImport/articleImport";
import { countLabel, runAction } from "@helpdesk/shared/utils";
import { Button } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { pagesSoFar, PHASE, useMinutesLeft } from "./importCardProgress";
import ImportPhases from "./ImportPhases.vue";
import ImportResult from "./ImportResult.vue";
import ImportRing from "./ImportRing.vue";
import type { CurrentImport } from "./articleImportState";

const props = defineProps<{
  current: CurrentImport;
  shownPhase: number;
  onPause: () => Promise<unknown>;
  onSync: () => Promise<void>;
  onResume: () => Promise<void>;
}>();
const emit = defineEmits<{ dismiss: []; changed: [] }>();

const isExpanded = ref(false);
const hasEnded = computed(() => props.shownPhase === PHASE.ended);
const isShowingSteps = computed(() => isExpanded.value && !hasEnded.value);
const pageCounts = computed(() => pagesSoFar(props.current));

const fractionRead = computed(() => {
  if (props.shownPhase === PHASE.draft) return 1;
  const { read, toRead } = pageCounts.value;
  return toRead ? Math.min(read / toRead, 1) : 0;
});

const phaseText = computed(() => {
  // expanded, the steps below say it
  if (isExpanded.value) return "";
  if (props.shownPhase === PHASE.find) return __("Finding pages");
  return props.shownPhase === PHASE.draft
    ? __("Creating drafts")
    : __("Reading pages");
});

const pageCountText = computed(() => {
  const { read, toRead } = pageCounts.value;
  if (props.shownPhase === PHASE.find) return "";
  return toRead
    ? __("{0} of {1} pages", [read, toRead])
    : countLabel(read, __("1 page"), __("{0} pages"));
});

const minutesLeft = useMinutesLeft(pageCounts);
const timeLeftText = computed(() =>
  props.shownPhase === PHASE.read && minutesLeft.value
    ? __("{0} min left", [minutesLeft.value])
    : ""
);

const summaryText = computed(() => {
  // expanded, the steps below show the count
  if (isExpanded.value) return "";
  return timeLeftText.value || pageCountText.value;
});

// asked for, and pending until the import ends
const isPausing = ref(false);
watch(hasEnded, () => (isPausing.value = false));

async function pause() {
  isPausing.value = true;
  const wasPauseRequested = await runAction(props.onPause, {
    fallback: __("Couldn't pause the sync"),
  });
  if (!wasPauseRequested) isPausing.value = false;
}
</script>
