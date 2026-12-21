<template>
  <div class="flex grow flex-col">
    <!-- Loading -->
    <div v-if="loading" class="flex items-center justify-center py-16">
      <LoadingIndicator class="size-10" />
    </div>

    <!-- Empty -->
    <div v-else-if="!feedbackCount.data" class="relative min-h-48 grow">
      <EmptyState
        :icon="LucideStar"
        :title="__('No feedback yet')"
        :description="
          __('Feedback from this contact will appear here once available.')
        "
      />
    </div>

    <!-- Content -->
    <section v-else class="flex grow flex-col">
      <FeedbackList :name="name" />
    </section>
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import { useContactFeedback } from "@/composables/contact";
import { __ } from "@/translation";
import { LoadingIndicator } from "frappe-ui";
import LucideStar from "~icons/lucide/star";
import FeedbackList from "./FeedbackList.vue";

const props = defineProps<{
  name: string;
}>();

const { feedbackCount, loading } = useContactFeedback(props.name);
</script>
