<template>
  <TicketSummary
    v-if="openFeature === 'ticket_summary'"
    @back="
      openFeature = null;
      features.reload();
    "
  />
  <SettingsLayoutBase v-else :title="__('AI Features')">
    <template #description>
      <p class="text-p-sm max-w-md text-ink-gray-6">
        {{
          __(
            "AI help for your agents. Each feature runs on its own AI agent, with the model and instructions you pick."
          )
        }}
      </p>
    </template>
    <template #content>
      <div
        v-if="features.loading && !features.data"
        class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <ErrorMessage v-else-if="features.error" :message="features.error" />
      <div v-else class="-mx-2">
        <div
          class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 px-2 text-sm text-ink-gray-5"
        >
          <div>{{ __("Feature") }}</div>
          <div>{{ __("Enabled") }}</div>
        </div>
        <hr class="mt-2 mx-2" />
        <div v-for="(feature, index) in features.data" :key="feature.name">
          <div
            class="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 px-2 hover:bg-surface-sidebar rounded-4"
          >
            <button
              type="button"
              class="min-w-0 flex flex-col justify-center min-h-14 -mx-2 px-2 py-2 text-start cursor-pointer rounded-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
              @click="openFeature = feature.name"
            >
              <span class="text-base-medium text-ink-gray-7">
                {{ feature.label }}
              </span>
              <span class="text-sm w-full text-ink-gray-5 mt-1 truncate">
                {{ feature.description }}
              </span>
            </button>
            <div class="flex justify-end">
              <Switch
                size="sm"
                :aria-label="__('Turn {0} on or off', [feature.label])"
                :model-value="feature.enabled"
                :disabled="toggle.loading"
                @update:model-value="(on) => onToggle(feature, on)"
              />
            </div>
          </div>
          <hr v-if="index !== features.data.length - 1" class="mx-2" />
        </div>
      </div>
      <ConfirmDialog
        v-if="turningOff"
        :model-value="true"
        @update:model-value="turningOff = null"
        :title="__('Turn off {0}', [turningOff.label])"
        :message="
          __(
            'Agents stop seeing summaries, and no new ones are made. Saved summaries are kept.'
          )
        "
        :on-confirm="
          () => {
            setEnabled(turningOff, false);
            turningOff = null;
          }
        "
      />
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import {
  createResource,
  ErrorMessage,
  LoadingIndicator,
  Switch,
  toast,
} from "frappe-ui";
import { ref } from "vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import TicketSummary from "./TicketSummary.vue";

type Feature = {
  name: string;
  label: string;
  description: string;
  enabled: boolean;
};

const openFeature = ref<string | null>(null);
const turningOff = ref<Feature | null>(null);

const features = createResource({
  url: "helpdesk.ai.features.get_features",
  method: "GET",
  auto: true,
});

const toggle = createResource({
  url: "helpdesk.ai.features.set_feature_enabled",
  onSuccess: () => features.reload(),
  onError: (error) => toast.error(error.messages?.[0] || error.message),
});

function setEnabled(feature: Feature, enabled: boolean) {
  toggle.submit({ feature: feature.name, enabled });
}

function onToggle(feature: Feature, on: boolean) {
  if (on) setEnabled(feature, true);
  else turningOff.value = feature;
}
</script>
