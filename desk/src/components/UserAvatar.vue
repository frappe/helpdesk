<template>
  <div class="flex items-center gap-2">
    <Avatar
      :label="user.full_name"
      :image="user.user_image"
      v-bind="$attrs"
      v-if="!hideAvatar"
    />
    <span
      v-if="expand"
      class="truncate capitalize text-base-medium text-ink-gray-9"
      :class="{
        'font-medium': strong,
      }"
    >
      {{ user.full_name }}
    </span>
  </div>
</template>
<script setup lang="ts">
import { useUserStore } from "@/stores/user";
import { Avatar } from "frappe-ui";
import { computed } from "vue";
const userStore = useUserStore();

const props = defineProps({
  name: {
    type: String,
    required: true,
  },
  expand: {
    type: Boolean,
    default: false,
  },
  strong: {
    type: Boolean,
    default: false,
  },
  hideAvatar: {
    type: Boolean,
    default: false,
  },
});
const user = computed(() => userStore.getUser(props.name));
</script>
