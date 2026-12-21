<template>
  <div :class="BELOW_FILTERS" class="grid grid-rows-[1fr]">
    <div class="min-h-0 overflow-hidden">
      <div
        class="mx-3 mb-4 rounded-5 border border-outline-gray-2 sm:mx-5"
        aria-live="polite"
      >
        <Transition v-bind="FOLD">
          <div v-if="phase < PHASE.closed" class="grid grid-rows-[1fr]">
            <div class="min-h-0 overflow-hidden">
              <div
                class="flex h-11 items-center gap-2 border-b border-outline-gray-1 pe-2 ps-4 text-base"
              >
                <span
                  class="lucide-globe me-0.5 size-4 shrink-0 text-ink-gray-6"
                  aria-hidden="true"
                />
                <span class="truncate text-ink-gray-8">
                  {{ displayUrl(current.url ?? "") }}
                </span>
                <span class="truncate text-ink-gray-5">
                  {{ __("to {0}", [current.category_name]) }}
                  <template v-if="isPartial">
                    ·
                    {{
                      __("first {0} of about {1} pages", [
                        current.page_limit,
                        current.pages_found,
                      ])
                    }}
                  </template>
                  <template v-else-if="current.before">
                    ·
                    {{
                      __("continuing after {0} pages", [current.before.pages])
                    }}
                  </template>
                </span>
                <Button
                  v-if="phase < PHASE.draft"
                  class="ms-auto"
                  :label="__('Stop')"
                  :loading="isStopping"
                  @click="stop"
                />
              </div>
              <div class="grid md:grid-cols-[20rem_minmax(0,1fr)]">
                <ImportSteps
                  class="flex flex-col justify-center p-4"
                  :steps="steps"
                />
                <ImportFeed
                  class="h-[10.75rem] overflow-hidden border-outline-gray-1 p-4 max-md:border-t md:border-s"
                  :current="current"
                  :phase="phase"
                />
              </div>
            </div>
          </div>
        </Transition>
        <Transition v-bind="FOLD">
          <div v-if="phase === PHASE.closed" class="grid grid-rows-[1fr]">
            <div class="min-h-0 overflow-hidden">
              <ImportResult
                :current="current"
                :on-sync="onSync"
                :on-raise-limit="onRaiseLimit"
                @dismiss="emit('dismiss')"
              />
            </div>
          </div>
        </Transition>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { getErrorMessage } from "@/utils";
import {
  FOLD,
  displayUrl,
} from "@helpdesk/shared/settings/WebsiteImport/websiteImport";
import { Button, toast } from "frappe-ui";
import { computed, ref, watch } from "vue";
import { PHASE, useImportSteps } from "./importDisplay";
import ImportFeed from "./ImportFeed.vue";
import ImportResult from "./ImportResult.vue";
import ImportSteps from "./ImportSteps.vue";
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
const emit = defineEmits<{ dismiss: [] }>();

const steps = useImportSteps(
  () => props.current,
  () => props.phase
);
const isPartial = computed(() => {
  const { pages_found, page_limit } = props.current;
  return Boolean(page_limit && pages_found && pages_found > page_limit);
});
const isStopping = ref(false);
watch(
  () => props.phase === PHASE.closed,
  () => (isStopping.value = false)
);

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
