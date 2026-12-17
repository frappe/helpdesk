<template>
  <div class="flex flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="text-lg-medium text-ink-gray-9">
          {{ __("Contacts") }}
        </div>
      </template>
      <template #right-header>
        <Button
          :label="__('Create')"
          theme="gray"
          variant="solid"
          @click="showNewContactModal = !showNewContactModal"
        >
          <template #prefix>
            <LucidePlus class="h-4 w-4" />
          </template>
        </Button>
      </template>
    </LayoutHeader>
    <ListViewBuilder :options="options" />
    <NewContactDialog v-model="showNewContactModal" />
  </div>
</template>
<script setup lang="ts">
import { LayoutHeader, ListViewBuilder } from "@/components";
import NewContactDialog from "@/components/contact/NewContactDialog.vue";
import { PhoneIcon } from "@/components/icons";
import { __ } from "@/translation";
import { Avatar, usePageMeta } from "frappe-ui";
import { computed, h } from "vue";
import LucideContact2 from "~icons/lucide/contact-2";
import { showNewContactModal } from "./dialogState";

const options = computed(() => {
  return {
    doctype: "Contact",
    selectable: true,
    showSelectBanner: true,
    columnConfig: {
      full_name: {
        prefix: ({ row }) => {
          return h(Avatar, {
            shape: "circle",
            image: row.image,
            label: row.name,
            size: "sm",
          });
        },
      },
      mobile_no: {
        prefix: ({ row }) => (row.mobile_no ? h(PhoneIcon) : null),
      },
    },
    emptyState: {
      title: __("No contacts found"),
      icon: LucideContact2,
      onCreate: () => (showNewContactModal.value = true),
      documentationLink: "https://docs.frappe.io/helpdesk/contact",
    },
    rowRoute: {
      name: "Contact",
      prop: "id",
    },
  };
});

usePageMeta(() => {
  return {
    title: "Contacts",
  };
});
</script>
