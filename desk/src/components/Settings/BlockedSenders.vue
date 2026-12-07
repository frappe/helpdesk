<template>
  <SettingsLayoutBase
    title="Blocked Senders"
    description="Mail from these is held in Suspended emails. Add an exact address, or a whole domain such as @example.com."
  >
    <template #header-bottom>
      <form class="flex items-center gap-2" @submit.prevent="add">
        <TextInput
          v-model="entry"
          class="min-w-0 flex-1"
          :placeholder="__('name@example.com or @example.com')"
          :aria-label="__('Address or domain')"
        />
        <Button
          type="submit"
          :label="__('Add')"
          :loading="senders.insert.loading"
          :disabled="!entry.trim()"
        />
      </form>
    </template>
    <template #content>
      <div
        v-if="senders.list.loading && !senders.data"
        class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <EmptyState
        v-else-if="!senders.data?.length"
        variant="badge"
        :icon="LucideBan"
        :title="__('No blocked senders')"
        :description="__('Add one to get started.')"
      />
      <div v-else class="-ms-2">
        <div class="ms-2 text-sm text-ink-gray-5">
          {{ __("Address or domain") }}
        </div>
        <hr class="mx-2 mt-2" />
        <div v-for="(row, index) in senders.data" :key="row.name">
          <div class="flex h-12.5 items-center gap-2 px-2">
            <span
              class="min-w-0 flex-1 truncate text-base-medium text-ink-gray-7"
              :title="row.name"
            >
              {{ row.name }}
            </span>
            <Button
              variant="ghost"
              icon="lucide-x"
              :label="__('Remove {0}', [row.name])"
              :tooltip="__('Remove')"
              @click="remove(row.name)"
            />
          </div>
          <hr v-if="index !== senders.data.length - 1" class="mx-2" />
        </div>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import EmptyState from "@/components/EmptyState.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import {
  Button,
  createListResource,
  LoadingIndicator,
  TextInput,
  toast,
} from "frappe-ui";
import { ref } from "vue";
import LucideBan from "~icons/lucide/ban";

const entry = ref("");
const senders = createListResource({
  doctype: "HD Blocked Sender",
  fields: ["name"],
  orderBy: "creation desc",
  pageLength: 999,
  auto: true,
});

function add() {
  const sender = entry.value.trim().toLowerCase();
  senders.insert.submit(
    { sender },
    {
      onSuccess() {
        entry.value = "";
        toast.success(__("{0} blocked", [sender]));
      },
    }
  );
}

function remove(name: string) {
  senders.delete.submit(name, {
    onSuccess: () => toast.success(__("{0} unblocked", [name])),
  });
}
</script>
