<template>
  <div :class="BELOW_FILTERS" class="grid grid-rows-[1fr]">
    <div class="min-h-0 overflow-hidden">
      <section
        :aria-label="__('Docs import')"
        class="mx-3 mb-4 rounded-5 border border-outline-gray-2 text-base sm:mx-5"
      >
        <ImportResult
          v-if="isClosed"
          :current="current"
          :on-sync="onSync"
          :on-raise-limit="onRaiseLimit"
          @dismiss="emit('dismiss')"
          @retried="emit('retried')"
        />
        <div v-else class="flex h-11 items-center gap-2.5 pe-2 ps-3">
          <ImportRing :share="share" :is-finding="phase === PHASE.find" />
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
              <span :key="nowText" class="block truncate text-ink-gray-5">
                {{ nowText }}
              </span>
            </Transition>
          </span>
          <span class="shrink-0 tabular-nums text-ink-gray-6">
            {{ countText }}
          </span>
          <div class="flex shrink-0 items-center gap-1">
            <Button
              v-if="phase < PHASE.draft"
              variant="ghost"
              :label="__('Stop')"
              :loading="isStopping"
              @click="stop"
            />
            <Button
              variant="ghost"
              :icon="isOpen ? 'lucide-chevron-up' : 'lucide-chevron-down'"
              :aria-label="isOpen ? __('Hide steps') : __('Show steps')"
              :aria-expanded="isOpen"
              @click="isOpen = !isOpen"
            />
          </div>
        </div>
        <div
          class="grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none"
          :class="isShowingSteps ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'"
          :inert="!isShowingSteps"
        >
          <div class="min-h-0 overflow-hidden">
            <div class="pb-3 pe-4 ps-3">
              <ImportPhases :current="current" :phase="phase" />
              <p
                v-if="note"
                class="mt-2 ps-[1.625rem] text-p-base text-ink-gray-5"
              >
                {{ note }}
              </p>
            </div>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import { displayUrl } from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { countLabel } from "@helpdesk/shared/utils";
import { Button, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { pagesThisRun, PHASE } from "./importDisplay";
import ImportPhases from "./ImportPhases.vue";
import ImportResult from "./ImportResult.vue";
import ImportRing from "./ImportRing.vue";
import type { WebsiteImport } from "./websiteImportState";

// The list's filters come next in the page. They show above the card, also when the list is empty.
const BELOW_FILTERS = "[&+*]:!relative [&+*]:order-first";

const props = defineProps<{
  current: WebsiteImport;
  phase: number;
  onStop: () => Promise<unknown>;
  onSync: (resume: boolean) => Promise<void>;
  onRaiseLimit: (limit: number) => Promise<void>;
}>();
const emit = defineEmits<{ dismiss: []; retried: [] }>();

const isOpen = ref(false);
const isClosed = computed(() => props.phase === PHASE.closed);
const isShowingSteps = computed(() => isOpen.value && !isClosed.value);
const pages = computed(() => pagesThisRun(props.current));

const share = computed(() => {
  if (props.phase === PHASE.draft) return 1;
  const { read, toRead } = pages.value;
  return toRead ? Math.min(read / toRead, 1) : 0;
});

const nowText = computed(() => {
  // open, the steps below say it
  if (isOpen.value) return "";
  if (props.phase === PHASE.find)
    return props.current.before
      ? __("Looking for more pages")
      : __("Looking for pages");
  return props.phase === PHASE.draft
    ? __("Creating drafts")
    : __("Reading pages");
});

const countText = computed(() => {
  const { read, toRead } = pages.value;
  if (isOpen.value || props.phase === PHASE.find) return "";
  return toRead
    ? __("{0} of {1} pages", [read, toRead])
    : countLabel(read, __("1 page"), __("{0} pages"));
});

const note = computed(() => {
  const { pages_found, page_limit } = props.current;
  if (page_limit && pages_found && pages_found > page_limit)
    return __("Reads the first {0} of about {1} pages", [
      page_limit,
      pages_found,
    ]);
  return "";
});

const isStopping = ref(false);
watch(isClosed, () => (isStopping.value = false));

async function stop() {
  isStopping.value = true;
  try {
    await props.onStop();
  } catch (error) {
    isStopping.value = false;
    toast.error(getErrorMessage(error));
  }
}
</script>
