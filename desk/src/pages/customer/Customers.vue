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
          v-if="canCreate"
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
import { Avatar, createResource, usePageMeta } from "frappe-ui";
import { computed, h, ref } from "vue";

const isDialogVisible = ref(false);

// an empty docname checks the permission on the doctype
const createPermission = createResource({
  url: "frappe.client.has_permission",
  params: { doctype: "HD Customer", docname: "", perm_type: "create" },
  auto: true,
});
const canCreate = computed(() =>
  Boolean(createPermission.data?.has_permission)
);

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
      title: __("No customers found"),
      icon: OrganizationsIcon,
      onCreate: canCreate.value
        ? () => (isDialogVisible.value = true)
        : undefined,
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
