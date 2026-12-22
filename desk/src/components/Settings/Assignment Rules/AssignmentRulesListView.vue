<template>
  <div
    v-if="assignmentRulesListData.loading && !assignmentRulesListData.data"
    class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
  >
    <LoadingIndicator class="w-4" />
  </div>
  <div v-else class="-ms-2 grow">
    <EmptyState
      v-if="!assignmentRulesListData.loading && !assignmentRulesList?.length"
      variant="badge"
      :icon="Settings"
      :title="__('No assignment rules found')"
      :on-create="goToNew"
      documentation-link="https://docs.frappe.io/helpdesk/assignment-rule"
      :on-clear-filters="
        assignmentRuleSearchQuery
          ? () => (assignmentRuleSearchQuery = '')
          : undefined
      "
    />
    <div v-else>
      <div class="grid grid-cols-12 items-center gap-4 text-sm text-ink-gray-5">
        <div class="col-span-7 ms-2">{{ __("Assignment rule") }}</div>
        <div class="col-span-3">{{ __("Priority") }}</div>
        <div class="col-span-2">{{ __("Enabled") }}</div>
      </div>
      <hr class="mt-2 mx-2" />
      <div
        v-for="(assignmentRule, index) in assignmentRulesList"
        :key="assignmentRule.name"
      >
        <AssignmentRuleListItem :data="assignmentRule" />
        <hr v-if="index !== assignmentRulesList.length - 1" class="mx-2" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import { LoadingIndicator } from "frappe-ui";
import { inject, Ref, ref, watch } from "vue";
import AssignmentRuleListItem from "./AssignmentRuleListItem.vue";
import {
  assignmentRulesActiveScreen,
  resetAssignmentRuleData,
} from "@/stores/assignmentRules";
import Settings from "~icons/lucide/settings-2";
import { AssignmentRuleListResourceSymbol } from "@/types";

const assignmentRulesListData = inject(AssignmentRuleListResourceSymbol);

const assignmentRulesList = ref(assignmentRulesListData.data || []);

const assignmentRuleSearchQuery = inject<Ref>("assignmentRuleSearchQuery");

const goToNew = () => {
  resetAssignmentRuleData();
  assignmentRulesActiveScreen.value = {
    screen: "view",
    data: null,
  };
};

watch(
  () => [assignmentRuleSearchQuery.value, assignmentRulesListData.data],
  ([query, data]) => {
    if (!query) {
      assignmentRulesList.value = data || [];
      return;
    }
    assignmentRulesList.value =
      data?.filter((item) => {
        return (
          item.name.toLowerCase().includes(query.toLowerCase()) ||
          item.description.toLowerCase().includes(query.toLowerCase())
        );
      }) || [];
  }
);
</script>
