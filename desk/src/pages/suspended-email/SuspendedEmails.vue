<template>
  <div class="flex min-h-0 flex-col">
    <LayoutHeader>
      <template #left-header>
        <ViewBreadcrumbs
          :label="__('Tickets')"
          route-name="TicketsAgent"
          :current-view="{
            label: __('Suspended emails'),
            icon: LucideMailWarning,
          }"
        />
      </template>
    </LayoutHeader>

    <div class="flex min-h-0 flex-1">
      <div class="relative flex min-w-0 flex-1 flex-col">
        <div class="flex items-center gap-2 px-5 py-5">
          <QuickFilter
            v-model:filters="view.filters.conditions.value"
            v-model:fields="view.quickFilter.fields.value"
            doctype="Communication"
          />
          <Reload
            class="ms-auto"
            :loading="emails.loading"
            @click="emails.reload()"
          />
        </div>

        <!-- the header as on the other agent lists (ListViewBuilder); the open row
             marks itself from its cell and takes the list's active surface -->
        <List
          class="[&_[data-slot=list-row]:has([data-open])]:bg-surface-gray-3 [&_[data-slot=list-header-border]]:hidden [&_[data-slot=list-header]]:mb-2 [&_[data-slot=list-header]]:rounded-4 [&_[data-slot=list-header]]:bg-surface-gray-2 [&_[data-slot=list-header]]:h-[33.5px] [&_[data-slot=list-header]_button]:text-sm"
          v-model:selection="selection"
          v-model:sort="view.sort.by.value"
          :columns="view.columns.shown.value"
          :rows="rows"
          :loading="emails.loading && !emails.data"
          :row-height="41"
          :row-link="(row) => ({ query: { ...route.query, email: row.name } })"
          gutter="calc(1.75rem - 1px)"
          @column-resize="view.columns.setWidth($event.fieldname, $event.width)"
          @column-reset="view.columns.resetWidth($event.fieldname)"
        >
          <template #cell="{ row, column }">
            <span
              class="truncate text-base text-ink-gray-7"
              :title="
                column.fieldname === 'creation'
                  ? dateFormat(row.creation)
                  : undefined
              "
              dir="auto"
              :data-open="row.name === openName || undefined"
            >
              {{ getCellText(row as HeldEmailRow, column.fieldname) }}
            </span>
          </template>
          <template #empty>
            <EmptyState v-bind="emptyState" />
          </template>
        </List>
        <ListBulkBar
          v-if="canManage"
          v-model:selection="selection"
          :actions="bulkActions"
        />
        <ListFooter
          v-if="rows.length"
          v-model:page-size="pageLength"
          class="px-5"
          :row-count="rows.length"
          :total-count="totalCount"
          :has-counts="Boolean(emails.data)"
          :page-size-options="[20, 50, 100]"
          @load-more="limit += pageLength"
        />
      </div>

      <aside
        v-if="openName"
        class="fixed inset-0 z-20 flex min-h-0 flex-col bg-surface-base lg:static lg:w-[28rem] lg:shrink-0 lg:border-s"
        :aria-label="__('Email')"
      >
        <!-- the outer buttons pull out so their icons line up with the text below -->
        <div class="flex h-12 shrink-0 items-center gap-1 border-b px-7">
          <Button
            class="-ms-2"
            variant="ghost"
            icon="lucide-chevron-up"
            :label="__('Previous email')"
            :tooltip="__('Previous email')"
            :disabled="openIndex <= 0"
            @click="move(-1)"
          />
          <Button
            variant="ghost"
            icon="lucide-chevron-down"
            :label="__('Next email')"
            :tooltip="__('Next email')"
            :disabled="openIndex < 0 || openIndex >= totalCount - 1"
            @click="move(1)"
          />
          <span
            v-if="openIndex >= 0"
            class="ms-1 text-sm tabular-nums text-ink-gray-5"
          >
            {{ __("{0} of {1}", [openIndex + 1, totalCount]) }}
          </span>
          <Button
            v-if="canManage"
            class="ms-auto lg:-me-2"
            variant="ghost"
            theme="red"
            icon="lucide-trash-2"
            :label="__('Delete')"
            :tooltip="__('Delete')"
            @click="confirmDelete([openName], true)"
          />
          <!-- beside the list an email is always open, so only a phone closes it -->
          <Button
            class="-me-2 lg:hidden"
            :class="{ 'ms-auto': !canManage }"
            variant="ghost"
            icon="lucide-x"
            :label="__('Close')"
            :tooltip="__('Close')"
            @click="open('')"
          />
        </div>
        <SuspendedEmailContent
          :name="openName"
          :recovering="recovery.loading"
          :unblocking="unblocking.loading"
          :blocked-at="blockedAt"
          :can-manage="canManage"
          @recover="recover([openName])"
          @block="(address) => block([address])"
          @unblock="unblock"
        />
      </aside>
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
import LayoutHeader from "@/components/LayoutHeader.vue";
import ViewBreadcrumbs from "@/components/ViewBreadcrumbs.vue";
import { Reload } from "@/components/view-controls";
import SuspendedEmailContent from "@/components/suspended-email/SuspendedEmailContent.vue";
import { useAuthStore } from "@/stores/auth";
import { __ } from "@/translation";
import { dateFormat } from "@/utils";
import { List, ListBulkBar, ListFooter } from "@framework/ui/experimental/List";
import { useListView } from "@framework/ui/ListView";
import { QuickFilter } from "@framework/ui/QuickFilter";
import { useMediaQuery } from "@vueuse/core";
import {
  Button,
  createResource,
  dayjsLocal,
  dialog,
  toast,
  usePageMeta,
} from "frappe-ui";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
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
  creation: string;
}

const columns = [
  { fieldname: "sender", label: __("Sender"), width: "12rem" },
  { fieldname: "subject", label: __("Subject") },
  {
    fieldname: "creation",
    label: __("Received"),
    width: "8rem",
    align: "right" as const,
  },
];

// the server filters held mail only by these, and sorts it only by the columns
const view = useListView("Communication");
view.restore({
  columns,
  sort: [{ fieldname: "creation", direction: "desc" }],
  quickFilterFields: ["sender", "subject"].map((fieldname) => ({
    fieldname,
    value: fieldname,
    label: columns.find((column) => column.fieldname === fieldname)!.label,
    fieldtype: "Data",
  })),
});

const selection = ref<string[]>([]);
const pageLength = ref(20);
const limit = ref(20);

// a growing page, so reloading after a change keeps what was shown
const emails = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_emails",
  makeParams: () => ({
    filters: view.filters.wire.value,
    order_by: view.sort.orderBy.value,
    page_length: limit.value,
  }),
  auto: true,
});

const rows = computed<HeldEmailRow[]>(() => emails.data?.data ?? []);
const totalCount = computed<number>(() => emails.data?.total_count ?? 0);
const hasMore = computed(() => rows.value.length < totalCount.value);

// a new query starts again from one page
const query = computed(() => [
  view.filters.wire.value,
  view.sort.orderBy.value,
  pageLength.value,
]);
watch(query, () => {
  limit.value = pageLength.value;
  selection.value = [];
});
watch([query, limit], () => emails.reload());

function getCellText(row: HeldEmailRow, key: string) {
  if (key === "sender") {
    return row.sender_full_name || row.sender || __("Unknown sender");
  }
  if (key === "subject") return row.subject || __("(No subject)");
  return dayjsLocal(row.creation).fromNow();
}

const emptyState = computed(() =>
  view.filters.wire.value.length
    ? {
        icon: LucideMail,
        title: "No emails match these filters",
        description: "Change or clear the filters to see more emails.",
        actions: [
          {
            label: __("Clear filters"),
            onClick: () => (view.filters.conditions.value = []),
          },
        ],
      }
    : {
        icon: LucideMailCheck,
        title: "No suspended emails",
        description:
          "Automated mail, delivery failures and mail from blocked senders show up here.",
      }
);

// the open mail lives in the URL, so a held mail can be linked to
const route = useRoute();
const router = useRouter();
const openName = computed(() => (route.query.email as string) || "");
const openIndex = computed(() =>
  rows.value.findIndex((row) => row.name === openName.value)
);

function open(name: string) {
  router.replace({ query: { ...route.query, email: name || undefined } });
}

function move(step: number) {
  const next = rows.value[openIndex.value + step];
  if (next) open(next.name);
}

// the open mail leaves when it no longer matches what is listed
watch(rows, () => {
  if (openName.value && openIndex.value < 0 && !hasMore.value) open("");
});

// beside the list an email is always open, the first one to start with
const isBesideList = useMediaQuery("(min-width: 1024px)");
watch(
  [rows, openName, isBesideList],
  () => {
    if (isBesideList.value && !openName.value && rows.value.length) {
      open(rows.value[0].name);
    }
  },
  { immediate: true }
);

const bulkActions = [
  { label: __("Recover"), onClick: (names: string[]) => recover(names) },
  {
    label: __("Block senders"),
    onClick: (names: string[]) =>
      block(
        rows.value
          .filter((row) => names.includes(row.name))
          .map((row) => row.sender)
      ),
  },
  {
    label: __("Delete"),
    theme: "red" as const,
    onClick: (names: string[]) => confirmDelete(names, false),
  },
];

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
  url: "helpdesk.api.suspended_email.recover_suspended_emails",
});

// refused mails stay listed; the server's reasons are toasted with the response
function recover(names: string[]) {
  recovery.submit(
    { names },
    {
      onSuccess(tickets: Record<string, string>) {
        const recovered = Object.keys(tickets);
        dropRows(recovered, true);
        if (recovered.length === 1) {
          toast.success(
            __("Recovered as ticket #{0}", [tickets[recovered[0]]])
          );
        } else if (recovered.length) {
          toast.success(__("{0} tickets created", [recovered.length]));
        }
      },
    }
  );
}

const blocking = createResource({
  url: "helpdesk.api.suspended_email.block_senders",
});
const blockedAt = ref(0);

function block(addresses: string[]) {
  blocking.submit(
    { addresses },
    {
      onSuccess(senders: string[]) {
        selection.value = [];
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

function unblock(address: string) {
  unblocking.submit(
    { address },
    {
      onSuccess() {
        blockedAt.value++;
        toast.success(__("{0} unblocked", [address]));
      },
    }
  );
}

function dropRows(names: string[], moveOn: boolean) {
  if (names.includes(openName.value)) {
    const next = rows.value[openIndex.value + 1];
    open((moveOn && next?.name) || "");
  }
  selection.value = [];
  emails.reload();
}

usePageMeta(() => ({ title: __("Suspended emails") }));
</script>
