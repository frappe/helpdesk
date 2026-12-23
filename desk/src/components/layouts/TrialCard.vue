<template>
  <Tooltip
    v-if="content && isSidebarCollapsed"
    :text="content.title"
    side="right"
  >
    <Button
      variant="ghost"
      :theme="content.theme === 'red' ? 'red' : 'gray'"
      icon="lucide-circle-alert"
      :label="content.title"
      @click="choosePlan"
    />
  </Tooltip>
  <SidebarCard
    v-else-if="content"
    :theme="content.theme"
    :title="content.title"
    :description="content.description"
    :action="{
      label: content.actionLabel,
      onClick: choosePlan,
    }"
  />
</template>

<script setup lang="ts">
import { openBillingSettings } from "@/components/Settings/settingsModal";
import { useBanners } from "@/composables/useBanners";
import { capture } from "@/telemetry";
import { __ } from "@/translation";
import type { BillingTrial } from "@frappe/cloud-sdk";
import {
  Button,
  dayjsLocal,
  SidebarCard,
  type SidebarCardProps,
  Tooltip,
} from "frappe-ui";
import { computed } from "vue";

type TrialCardContent = Required<
  Pick<SidebarCardProps, "theme" | "title" | "description">
> & { actionLabel: string };

defineProps<{ isSidebarCollapsed?: boolean }>();

const URGENT_DAYS = 3;

const { banner } = useBanners();

function choosePlan() {
  capture("upgrade_plan_from_trial_banner");
  openBillingSettings();
}

const content = computed(() => {
  const trial = banner("trial")?.trial;
  return trial && trialCardContent(trial);
});

function trialCardContent(trial: BillingTrial): TrialCardContent {
  if (trial.state === "Ended") {
    return {
      theme: "red",
      title: __("Your trial has ended"),
      description: trial.deletes_on
        ? __("Your site will be deleted on {0}. Choose a plan to keep it.", [
            dayjsLocal(trial.deletes_on).format("D MMM"),
          ])
        : __("Choose a plan to keep using your site."),
      actionLabel: __("Choose a plan"),
    };
  }
  if (trial.held) {
    return {
      theme: "amber",
      title: __("Your plan is over your spending limit"),
      description: __(
        "Raise the limit or choose a smaller plan to end your trial."
      ),
      actionLabel: __("Manage billing"),
    };
  }
  return {
    theme: trial.days_left <= URGENT_DAYS ? "amber" : "gray",
    title: endsInTitle(trial.days_left),
    description: __("Choose a plan to keep your site after the trial."),
    actionLabel: __("Choose a plan"),
  };
}

function endsInTitle(daysLeft: number) {
  if (daysLeft <= 0) return __("Your trial ends today");
  if (daysLeft === 1) return __("Your trial ends tomorrow");
  return __("Your trial ends in {0} days", [String(daysLeft)]);
}
</script>
