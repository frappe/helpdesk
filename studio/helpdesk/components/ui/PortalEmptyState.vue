<template>
  <div class="relative min-h-60">
    <EmptyState :icon="glyph" :title="title" :description="description" />
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import LucideBuilding2 from "~icons/lucide/building-2";
import LucideTicket from "~icons/lucide/ticket";
import PortalArticleIcon from "@helpdesk/shared/ArticleIcon.vue";
import EmptyState from "@helpdesk/shared/EmptyState.vue";

const GLYPHS = {
  organization: LucideBuilding2,
  article: PortalArticleIcon,
  ticket: LucideTicket,
};

const props = withDefaults(
  defineProps<{
    title: string;
    description?: string;
    icon?: keyof typeof GLYPHS;
  }>(),
  { icon: "article" }
);

const glyph = computed(() => GLYPHS[props.icon] || GLYPHS.article);
</script>
