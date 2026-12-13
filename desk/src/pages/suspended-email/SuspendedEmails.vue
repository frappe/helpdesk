<template>
  <div class="flex min-h-0 flex-col">
    <LayoutHeader>
      <template #left-header>
        <TicketViewBreadcrumbs
          :current-view="{
            label: __('Suspended emails'),
            icon: LucideMailWarning,
          }"
        />
      </template>
    </LayoutHeader>

    <div class="flex min-h-0 flex-1">
      <div class="relative flex min-w-0 flex-1 flex-col">
        <!-- as in ListViewBuilder: out of the flow when empty, so the empty state centers -->
        <div
          :class="[
            'flex items-center justify-between gap-2 px-5 pb-4 pt-4',
            rows.length || !emails.data ? 'relative' : 'absolute inset-x-0',
          ]"
        >
          <!-- scrolls sideways on a phone, as the ticket list's filters do -->
          <div
            class="-ms-1 flex flex-1 items-center gap-2 overflow-x-auto py-1 pe-4 ps-1"
          >
            <TextInput
              v-model="sender"
              class="!min-w-36 max-w-36"
              type="text"
              :placeholder="__('Sender')"
              :aria-label="__('Filter by sender')"
            />
            <TextInput
              v-model="subject"
              class="!min-w-36 max-w-36"
              type="text"
              :placeholder="__('Subject')"
              :aria-label="__('Filter by subject')"
            />
            <Select
              v-model="heldAs"
              class="!min-w-36 max-w-36"
              :options="heldAsOptions"
              :aria-label="__('Filter by why it was held')"
            />
          </div>
          <div class="-ms-2 h-5 border-s" />
          <div class="flex items-center gap-2 ps-0.5">
            <Reload :loading="emails.loading" @click="emails.reload()" />
            <Button
              :icon-left="
                order === 'desc'
                  ? 'lucide-arrow-down-wide-narrow'
                  : 'lucide-arrow-up-narrow-wide'
              "
              :label="
                order === 'desc' ? __('Newest first') : __('Oldest first')
              "
              @click="order = order === 'desc' ? 'asc' : 'desc'"
            />
          </div>
        </div>

        <ListView
          v-if="rows.length"
          ref="listView"
          class="min-h-0 flex-1 !w-full px-3 sm:px-5"
          :columns="columns"
          :rows="rows"
          row-key="name"
          :options="{
            selectable: canManage,
            showTooltip: false,
            onRowClick: (row: HeldEmailRow) => (openName = row.name),
          }"
        >
          <ListHeader>
            <ListHeaderItem
              v-for="column in columns"
              :key="column.key"
              :item="column"
            />
          </ListHeader>
          <ListRows>
            <!-- the open email is set by the panel too, so its row is marked here -->
            <ListRow
              v-for="row in rows"
              :key="row.name"
              :row="row"
              :class="row.name === openName && '!bg-surface-gray-2'"
              :aria-current="row.name === openName || undefined"
              v-slot="{ column }"
              class="truncate text-base"
            >
              <ListRowItem
                :item="row[column.key]"
                :column="column"
                :row="row"
                :align="column.align"
              >
                <span
                  class="truncate"
                  :class="column.key === 'sender' && 'text-base-medium'"
                  :title="
                    column.key === 'creation'
                      ? dateFormat(row.creation)
                      : undefined
                  "
                  dir="auto"
                >
                  {{ getCellText(row, column.key) }}
                </span>
              </ListRowItem>
            </ListRow>
          </ListRows>
          <ListSelectBanner>
            <template #actions="{ selections }">
              <div class="flex items-center gap-1">
                <Button
                  variant="ghost"
                  icon-left="lucide-ticket-plus"
                  :label="__('Recover')"
                  :loading="bulkRecovery.loading"
                  @click="recoverMany([...selections])"
                />
                <Button
                  variant="ghost"
                  icon-left="lucide-ban"
                  :label="__('Block senders')"
                  :loading="blocking.loading"
                  @click="block([...selections])"
                />
                <Dropdown
                  :options="[
                    {
                      label: __('Delete'),
                      icon: 'lucide-trash-2',
                      theme: 'red',
                      onClick: () => confirmDelete([...selections], false),
                    },
                  ]"
                >
                  <Button
                    variant="ghost"
                    icon="lucide-more-horizontal"
                    :label="__('More actions')"
                  />
                </Dropdown>
              </div>
            </template>
          </ListSelectBanner>
        </ListView>
        <ListViewSkeleton
          v-else-if="emails.loading && !emails.data"
          :columns="columns"
        />
        <EmptyState v-else-if="emails.data" v-bind="emptyState" />

        <div v-if="rows.length" class="border-t px-3 py-2 sm:px-5">
          <ListFooter
            v-model="pageLength"
            :options="{ rowCount: rows.length, totalCount }"
            @loadMore="limit += pageLength"
          >
            <!-- as in ListViewBuilder: the footer's own page size picker renders nothing -->
            <template #left>
              <TabButtons
                v-model="pageLength"
                :options="
                  [20, 50, 100].map((o) => ({ label: String(o), value: o }))
                "
              />
            </template>
          </ListFooter>
        </div>
      </div>

      <SuspendedEmailPanel
        v-if="openName"
        class="fixed inset-0 z-20 lg:static lg:w-[28rem] lg:shrink-0 lg:border-s"
        :name="openName"
        :index="openIndex"
        :total="totalCount"
        :recovering="recovery.loading"
        :unblocking="unblocking.loading"
        :blocked-at="blockedAt"
        :can-manage="canManage"
        @move="move"
        @remove="confirmDelete([openName], true)"
        @recover="recover"
        @block="block([openName])"
        @unblock="unblock"
        @close="openName = ''"
      />
      <!-- the column keeps its place even with no email to show -->
      <div v-else class="relative hidden w-[28rem] shrink-0 border-s lg:block">
        <EmptyState
          v-if="emails.data"
          :icon="LucideMailOpen"
          title="No email open"
          :description="
            rows.length
              ? 'Pick an email in the list to read it here.'
              : 'Emails open here when there are some to read.'
          "
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@/components/EmptyState.vue";
import ListViewSkeleton from "@helpdesk/shared/ListViewSkeleton.vue";
import LayoutHeader from "@/components/LayoutHeader.vue";
import TicketViewBreadcrumbs from "@/components/TicketViewBreadcrumbs.vue";
import { Reload } from "@/components/view-controls";
import SuspendedEmailPanel from "@/components/suspended-email/SuspendedEmailPanel.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { dateFormat } from "@/utils";
import { refDebounced, useMediaQuery } from "@vueuse/core";
import {
  Button,
  createResource,
  dayjsLocal,
  dialog,
  Dropdown,
  Select,
  TabButtons,
  TextInput,
  toast,
  usePageMeta,
} from "frappe-ui";
import {
  ListFooter,
  ListHeader,
  ListHeaderItem,
  ListRow,
  ListRowItem,
  ListRows,
  ListSelectBanner,
  ListView,
} from "frappe-ui/experimental";
import { computed, ref, watch } from "vue";
import LucideMail from "~icons/lucide/mail";
import LucideMailCheck from "~icons/lucide/mail-check";
import LucideMailOpen from "~icons/lucide/mail-open";
import LucideMailWarning from "~icons/lucide/mail-warning";

// agents read held mail; only managers act on it
const { isAdmin, isManager } = useAuthStore();
const canManage = isAdmin || isManager;

interface HeldEmailRow {
  name: string;
  sender: string;
  sender_full_name: string;
  subject: string;
  held_as: string;
  creation: string;
}

const columns = [
  { key: "sender", label: __("Sender"), width: "12rem" },
  { key: "subject", label: __("Subject"), width: "minmax(0,1fr)" },
  { key: "held_as", label: __("Held As"), width: "9rem" },
  { key: "creation", label: __("Received"), width: "8rem", align: "right" },
];

const sender = ref("");
const subject = ref("");
const heldAs = ref("");
const order = ref<"asc" | "desc">("desc");
const listView = ref();
const pageLength = ref(20);
const limit = ref(20);
const openName = ref("");

const heldAsOptions = [
  { label: __("Any reason"), value: "" },
  { label: __("Automated mail"), value: "Automated mail" },
  { label: __("Delivery failure"), value: "Delivery failure" },
  { label: __("Blocked sender"), value: "Blocked sender" },
];

const debouncedSender = refDebounced(sender, 300);
const debouncedSubject = refDebounced(subject, 300);
const filters = computed(() => ({
  sender: debouncedSender.value.trim(),
  subject: debouncedSubject.value.trim(),
  held_as: heldAs.value,
}));
const isFiltered = computed(() => Object.values(filters.value).some(Boolean));

// a growing page, so reloading after a change keeps what was shown
const emails = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_emails",
  makeParams: () => ({
    filters: filters.value,
    order: order.value,
    page_length: limit.value,
  }),
  auto: true,
});

const rows = computed<HeldEmailRow[]>(() => emails.data?.data ?? []);
const totalCount = computed<number>(() => emails.data?.total_count ?? 0);
const hasMore = computed(() => rows.value.length < totalCount.value);

function getCellText(row: HeldEmailRow, key: string) {
  if (key === "sender") {
    return row.sender_full_name || row.sender || __("Unknown sender");
  }
  if (key === "subject") return row.subject || __("(No subject)");
  if (key === "held_as") return __(row.held_as);
  return dayjsLocal(row.creation).fromNow();
}
const openIndex = computed(() =>
  rows.value.findIndex((row) => row.name === openName.value)
);

// a new query starts again from one page
watch([filters, order, pageLength], () => {
  limit.value = pageLength.value;
  clearSelection();
});
watch([filters, order, limit], () => emails.reload());

function clearSelection() {
  listView.value?.toggleAllRows(false);
}

// the open mail leaves when it no longer matches what is listed
watch(rows, () => {
  if (openName.value && openIndex.value < 0 && !hasMore.value) {
    openName.value = "";
  }
});

const emptyState = computed(() =>
  isFiltered.value
    ? {
        icon: LucideMail,
        title: "No emails match these filters",
        description: "Change or clear the filters to see more emails.",
        actions: [{ label: __("Clear filters"), onClick: clearFilters }],
      }
    : {
        icon: LucideMailCheck,
        title: "No suspended emails",
        description:
          "Automated mail, delivery failures and mail from blocked senders show up here.",
      }
);

function clearFilters() {
  sender.value = subject.value = heldAs.value = "";
}

// beside the list an email is always open, the first one to start with
const isBesideList = useMediaQuery("(min-width: 1024px)");
watch(
  [rows, openName, isBesideList],
  () => {
    if (isBesideList.value && !openName.value && rows.value.length) {
      openName.value = rows.value[0].name;
    }
  },
  { immediate: true }
);

function move(step: number) {
  const next = rows.value[openIndex.value + step];
  if (next) openName.value = next.name;
}

const deletion = createResource({
  url: "helpdesk.api.suspended_email.delete_suspended_emails",
});

function confirmDelete(names: string[], moveOn: boolean) {
  const count = names.length;
  dialog.danger({
    title: count === 1 ? __("Delete email") : __("Delete {0} emails", [count]),
    message:
      count === 1
        ? __("This email moves to the trash and no ticket is made from it.")
        : __("These {0} emails move to the trash and no tickets are made.", [
            count,
          ]),
    confirmLabel: __("Delete"),
    onConfirm: async () => {
      await deletion.submit({ names });
      dropRows(names, moveOn);
      toast.success(
        count === 1 ? __("Email deleted") : __("{0} emails deleted", [count])
      );
    },
  });
}

const recovery = createResource({
  url: "helpdesk.api.suspended_email.recover_suspended_email",
});

// a refusal is toasted by the app's fallback error handler (main.js)
function recover() {
  const name = openName.value;
  recovery.submit(
    { name },
    {
      onSuccess(ticket: string) {
        dropRows([name], true);
        toast.success(__("Recovered as ticket #{0}", [ticket]));
      },
    }
  );
}

const bulkRecovery = createResource({
  url: "helpdesk.api.suspended_email.recover_suspended_emails",
});

// refused mails stay listed; the server's reasons are toasted with the response
function recoverMany(names: string[]) {
  bulkRecovery.submit(
    { names },
    {
      onSuccess(tickets: Record<string, string>) {
        const recovered = Object.keys(tickets);
        dropRows(recovered, false);
        if (!recovered.length) return;
        toast.success(
          recovered.length === 1
            ? __("1 ticket created")
            : __("{0} tickets created", [recovered.length])
        );
      },
    }
  );
}

const blocking = createResource({
  url: "helpdesk.api.suspended_email.block_senders",
});
const blockedAt = ref(0);

function block(names: string[]) {
  blocking.submit(
    { names },
    {
      onSuccess(senders: string[]) {
        clearSelection();
        blockedAt.value++;
        toast.success(
          senders.length === 1
            ? __("{0} blocked", [senders[0]])
            : __("{0} senders blocked", [senders.length])
        );
      },
    }
  );
}

const unblocking = createResource({
  url: "helpdesk.api.suspended_email.unblock_sender",
});

function unblock() {
  unblocking.submit(
    { name: openName.value },
    {
      onSuccess(address: string) {
        blockedAt.value++;
        toast.success(__("{0} unblocked", [address]));
      },
    }
  );
}

function dropRows(names: string[], moveOn: boolean) {
  if (names.includes(openName.value)) {
    const next = rows.value[openIndex.value + 1];
    openName.value = (moveOn && next?.name) || "";
  }
  clearSelection();
  emails.reload();
}

usePageMeta(() => ({ title: __("Suspended emails") }));
</script>
