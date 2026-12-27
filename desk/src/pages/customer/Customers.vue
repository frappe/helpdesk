<template>
  <div class="flex flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="text-lg-medium text-ink-gray-9">
          {{ __("Customers") }}
        </div>
      </template>
      <template #right-header>
        <Button
          :label="__('Create')"
          theme="gray"
          variant="solid"
          class="rtl:flex-row-reverse"
          @click="isDialogVisible = !isDialogVisible"
        >
          <template #prefix>
            <LucidePlus class="h-4 w-4" />
          </template>
        </Button>
      </template>
    </LayoutHeader>
    <ListViewBuilder :options="options" />
    <NewCustomerDialog v-model="isDialogVisible" />
  </div>
</template>

<script setup lang="ts">
import LayoutHeader from "@/components/LayoutHeader.vue";
import ListViewBuilder from "@/components/ListViewBuilder.vue";
import NewCustomerDialog from "@/components/customer/NewCustomerDialog.vue";
import { OrganizationsIcon, PhoneIcon } from "@/components/icons";
import { __ } from "@/translation";
import { Avatar, usePageMeta } from "frappe-ui";
import { computed, h, ref } from "vue";

const isDialogVisible = ref(false);

// const emptyMessage = "No Customers Found";

const options = computed(() => {
  return {
    doctype: "HD Customer",
    selectable: true,
    showSelectBanner: true,
    columnConfig: {
      name: {
        prefix: ({ row }) => {
          return h(Avatar, {
            shape: "circle",
            image: row.image,
            label: row.customer_name,
            size: "sm",
          });
        },
        custom: ({ row }) =>
          h(
            "span",
            {
              class: "truncate text-base text-ink-gray-6",
              title: row.customer_name,
            },
            row.customer_name
          ),
      },
      mobile_no: {
        prefix: ({ row }) => (row.mobile_no ? h(PhoneIcon) : null),
      },
    },
    emptyState: {
      title: __("No customers found"),
      icon: OrganizationsIcon,
      onCreate: () => (isDialogVisible.value = true),
      documentationLink: "https://docs.frappe.io/helpdesk/customer",
    },
    rowRoute: {
      name: "Customer",
      prop: "id",
    },
  };
});

usePageMeta(() => {
  return {
    title: "Customers",
  };
});
</script>
