<template>
  <SettingsLayoutBase
    title="Email Blocklist"
    :description="
      __(
        'Mails received from these email addresses are held in Suspended emails.'
      )
    "
  >
    <template #header-bottom>
      <form class="flex items-center gap-2" @submit.prevent="add">
        <TextInput
          v-model="entry"
          class="min-w-0 flex-1"
          :placeholder="__('name@example.com')"
          :aria-label="__('Email address')"
        />
        <Button
          type="submit"
          :label="__('Add')"
          :loading="adding.loading"
          :disabled="!entry.trim()"
        />
      </form>
    </template>
    <template #content>
      <div
        v-if="senders.loading && !senders.data"
        class="flex items-center justify-center absolute inset-x-0 top-5.5 bottom-0"
      >
        <LoadingIndicator class="w-4" />
      </div>
      <EmptyState
        v-else-if="!senders.data?.length"
        variant="badge"
        :icon="LucideBan"
        :title="__('No blocked emails')"
        :description="__('Add one to get started.')"
        documentation-link="https://docs.frappe.io/helpdesk/working-with-tickets/suspended-emails"
      />
      <div v-else>
        <div
          class="border-b border-outline-gray-2 pb-2 text-sm text-ink-gray-5"
        >
          {{ __("Email address") }}
        </div>
        <ul class="divide-y divide-outline-gray-1">
          <li
            v-for="address in senders.data"
            :key="address"
            class="flex items-center justify-between gap-2 py-1.5"
          >
            <span class="truncate text-base text-ink-gray-8" :title="address">{{
              address
            }}</span>
            <Button
              variant="ghost"
              icon="lucide-x"
              :label="__('Remove {0}', [address])"
              :tooltip="__('Remove')"
              @click="remove(address)"
            />
          </li>
        </ul>
      </div>
    </template>
  </SettingsLayoutBase>
</template>

<script setup lang="ts">
import EmptyState from "@helpdesk/shared/EmptyState.vue";
import SettingsLayoutBase from "@/components/layouts/SettingsLayoutBase.vue";
import { __ } from "@/translation";
import {
  Button,
  createResource,
  LoadingIndicator,
  TextInput,
  toast,
} from "frappe-ui";
import { ref } from "vue";
import LucideBan from "~icons/lucide/ban";

const entry = ref("");
const senders = createResource({
  url: "helpdesk.api.suspended_email.get_blocked_senders",
  auto: true,
});
const adding = createResource({
  url: "helpdesk.api.suspended_email.block",
});
const removing = createResource({
  url: "helpdesk.api.suspended_email.unblock",
});

function add() {
  adding.submit(
    { address: entry.value },
    {
      onSuccess(address: string) {
        entry.value = "";
        senders.reload();
        toast.success(__("{0} blocked.", [address]));
      },
    }
  );
}

function remove(address: string) {
  removing.submit(
    { address },
    {
      onSuccess() {
        senders.reload();
        toast.success(__("{0} unblocked.", [address]));
      },
    }
  );
}
</script>
