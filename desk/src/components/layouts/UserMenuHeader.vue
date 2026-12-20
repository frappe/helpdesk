<template>
  <!-- the inline cursor beats the menu's not-allowed one -->
  <div class="flex items-center gap-2 px-2 py-1.5" style="cursor: default">
    <Avatar
      :image="authStore.userImage"
      :label="authStore.userName"
      size="xl"
    />
    <div class="flex min-w-0 flex-col gap-0.5">
      <div class="truncate text-sm font-semibold text-ink-gray-9">
        {{ authStore.userName }}
      </div>
      <div class="truncate text-xs text-ink-gray-5">
        {{ authStore.userEmail }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useAuthStore } from "@/stores/auth";
import { Avatar } from "frappe-ui";

const authStore = useAuthStore();
</script>
