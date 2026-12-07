<template>
  <SettingsLayoutBase
    title="Blocked Senders"
    description="Mail from these is held in Suspended emails. Add an exact address, or a whole domain such as @example.com."
  >
    <template #content>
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
      <ul v-if="senders.data?.length" class="mt-4 divide-y">
        <li
          v-for="row in senders.data"
          :key="row.name"
          class="flex h-10 shrink-0 items-center gap-2"
        >
          <span
            class="min-w-0 flex-1 truncate text-base text-ink-gray-8"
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
        </li>
      </ul>
      <p v-else-if="!senders.list.loading" class="mt-4 text-sm text-ink-gray-5">
        {{ __("No blocked senders") }}
      </p>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import { Button, createListResource, TextInput, toast } from "frappe-ui";
import { ref } from "vue";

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
  if (senders.data?.some((row) => row.name === sender)) {
    toast.error(__("{0} is already blocked", [sender]));
    return;
  }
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
