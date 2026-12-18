<template>
  <SidebarCard
    v-if="!isSidebarCollapsed"
    :icon="LucideShieldAlert"
    :title="title"
    :description="description"
    :action="{ label: __('Learn more'), onClick: () => (showDialog = true) }"
  />
  <Tooltip v-else :text="title" side="right">
    <Button
      variant="ghost"
      :icon="LucideShieldAlert"
      :aria-label="title"
      @click="showDialog = true"
    />
  </Tooltip>
  <Dialog v-model:open="showDialog" :title="dialogTitle">
    <template #default>
      <div class="flex flex-col gap-3 text-p-base text-ink-gray-7">
        <slot />
        <p class="text-p-sm text-ink-gray-5">
          {{ __("You won't see this notice again.") }}
        </p>
      </div>
    </template>
    <template #actions>
      <!-- a banner can replace "Got it"; its buttons call dismiss -->
      <slot name="actions" :dismiss="confirm" />
      <Button
        v-if="!$slots.actions"
        class="w-full"
        variant="solid"
        :label="confirmLabel || __('Got it')"
        :loading="confirming"
        @click="confirm"
      />
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { type BannerName, useBanners } from "@/composables/useBanners";
import { __ } from "@/translation";
import { SidebarCard, Tooltip } from "frappe-ui";
import { ref } from "vue";
import LucideShieldAlert from "~icons/lucide/shield-alert";

const props = defineProps<{
  banner: BannerName;
  title: string;
  description: string;
  dialogTitle: string;
  isSidebarCollapsed: boolean;
  confirmLabel?: string;
  beforeDismiss?: () => Promise<unknown>;
}>();

const { dismiss } = useBanners();
const showDialog = defineModel<boolean>("open", { default: false });
const confirming = ref(false);

async function confirm() {
  confirming.value = true;
  try {
    await props.beforeDismiss?.();
    await dismiss(props.banner);
    showDialog.value = false;
  } catch {
  } finally {
    confirming.value = false;
  }
}
</script>
