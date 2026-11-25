<template>
  <Dropdown :options="options" :match-trigger-width="!collapsed">
    <template #default="{ open }">
      <button
        class="flex h-12 items-center rounded-5 py-2 duration-300 ease-in-out"
        :class="
          collapsed
            ? 'w-auto px-0'
            : open
            ? 'w-full px-2 bg-surface-base shadow-sm'
            : 'w-full px-2 hover:bg-surface-gray-3'
        "
      >
<<<<<<< HEAD
        <BrandLogo />
=======
        <Brand :logo="config.brandLogo" size="lg" class="shrink-0">
          <template #fallback>
            <HDLogo class="size-8 shrink-0 rounded-4" />
          </template>
        </Brand>
>>>>>>> a06eca5 (fix(sidebar): keep the brand logo square when the sidebar is collapsed (#4116))
        <div
          class="flex flex-1 flex-col text-start duration-300 ease-in-out overflow-hidden rtl:items-start pe-2"
          :class="
            collapsed
              ? 'ms-0 w-0 overflow-hidden opacity-0'
              : 'ms-2 w-auto opacity-100'
          "
        >
          <div class="text-base-medium leading-none text-ink-gray-9 truncate">
            {{ config.brandName || "Helpdesk" }}
          </div>
          <div class="mt-1 text-sm text-ink-gray-7">
            {{ authStore.userName }}
          </div>
        </div>
        <div
          class="duration-300 ease-in-out"
          :class="
            collapsed
              ? 'ms-0 w-0 overflow-hidden opacity-0'
              : 'ms-2 relative start-[-2.5px] w-auto opacity-100'
          "
        >
          <LucideChevronDown
            class="h-4 w-4 text-ink-gray-5"
            aria-hidden="true"
          />
        </div>
      </button>
    </template>
  </Dropdown>
</template>

<script setup lang="ts">
import LucideChevronDown from "~icons/lucide/chevron-down";
import BrandLogo from "@/components/BrandLogo.vue";
import { useAuthStore } from "@/stores/auth";
import { useConfigStore } from "@/stores/config";
import { useSidebarStore } from "@/stores/sidebar";
import { Dropdown } from "frappe-ui";
import { computed } from "vue";

const config = useConfigStore();

const props = defineProps({
  options: {
    type: Array,
    required: true,
  },
  isCollapsed: {
    type: Boolean,
    default: null,
  },
});

const authStore = useAuthStore();
const sidebarStore = useSidebarStore();

const collapsed = computed(() => props.isCollapsed ?? !sidebarStore.isExpanded);
</script>
