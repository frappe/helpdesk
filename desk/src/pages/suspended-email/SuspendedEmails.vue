<template>
  <div class="flex min-h-0 flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="text-lg-medium text-ink-gray-9">
          {{ __("Suspended emails") }}
        </div>
      </template>
    </LayoutHeader>

    <div class="flex min-h-0 flex-1">
      <div class="flex min-w-0 flex-1 flex-col">
        <div
          v-if="rows.length || filtered || emails.loading"
          role="search"
          class="grid grid-cols-2 gap-2 px-3 py-4 sm:flex sm:flex-wrap sm:items-center sm:px-5"
        >
          <TextInput
            v-model="filters.sender"
            class="sm:w-36"
            :placeholder="__('Sender')"
            :aria-label="__('Filter by sender')"
          />
          <TextInput
            v-model="filters.subject"
            class="sm:w-36"
            :placeholder="__('Subject')"
            :aria-label="__('Filter by subject')"
          />
          <!-- null shows the placeholder, so an unset filter reads like the inputs -->
          <Select
            :model-value="filters.held_as || null"
            class="sm:w-40"
            :options="reasonOptions"
            :placeholder="__('Reason')"
            :aria-label="__('Held as')"
            @update:model-value="filters.held_as = unlessAll($event)"
          />
          <Select
            :model-value="filters.received || null"
            class="sm:w-36"
            :options="periodOptions"
            :placeholder="__('Received')"
            :aria-label="__('Received')"
            @update:model-value="filters.received = unlessAll($event)"
          >
            <template #prefix>
              <LucideClock class="size-4 shrink-0 text-ink-gray-5" />
            </template>
          </Select>
          <Button
            v-if="hasFilters"
            variant="ghost"
            class="col-span-2 justify-self-start"
            :label="__('Clear filters')"
            @click="clearFilters"
          />
        </div>

        <ListViewSkeleton
          v-if="emails.loading && !rows.length"
          :columns="columns"
          :footer="false"
          aria-busy="true"
        />

        <div
          v-else-if="emails.error"
          role="alert"
          class="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center"
        >
          <LucideTriangleAlert class="size-6 text-ink-gray-5" />
          <p class="text-base text-ink-gray-8">
            {{ __("Couldn't load suspended emails") }}
          </p>
          <Button :label="__('Retry')" @click="emails.reload()" />
        </div>

        <ListView
          v-else-if="rows.length"
          ref="listView"
          class="!w-full min-h-0 flex-1"
          row-key="name"
          :columns="columns"
          :rows="rows"
          :options="{
            selectable: true,
            showTooltip: false,
            rowHeight: isMobileView ? 56 : 40,
            onRowClick: (row) => (openName = row.name),
            selectionText: (count) =>
              count === 1
                ? __('1 row selected')
                : __('{0} rows selected', [count]),
          }"
        >
          <ListHeader class="mx-3 sm:mx-5" />
          <ListRows class="mx-3 sm:mx-5">
            <ListRow
              v-for="row in rows"
              :key="row.name"
              v-slot="{ column }"
              :row="row"
              :class="row.name === openName && '!bg-surface-gray-2'"
              :aria-current="row.name === openName || undefined"
            >
              <div v-if="column.key === 'sender'" class="min-w-0 text-start">
                <div
                  dir="auto"
                  class="truncate text-base-medium text-ink-gray-9"
                >
                  {{ senderLabel(row) }}
                </div>
                <div
                  v-if="isMobileView"
                  dir="auto"
                  class="truncate text-sm text-ink-gray-6"
                >
                  {{ row.subject || __("(No subject)") }}
                </div>
              </div>
              <div
                v-else-if="column.key === 'subject'"
                dir="auto"
                class="truncate text-start text-base text-ink-gray-8"
                :title="row.subject"
              >
                {{ row.subject || __("(No subject)") }}
              </div>
              <div
                v-else
                class="truncate text-sm text-ink-gray-5"
                :title="dayjsLocal(row.creation).format('D MMM YYYY, HH:mm')"
              >
                {{ dayjsLocal(row.creation).fromNow() }}
              </div>
            </ListRow>
          </ListRows>
          <ListSelectBanner :class="isMobileView && '!min-w-0'">
            <template #actions="{ selections }">
              <!-- three actions do not fit a phone, so they fold into a menu -->
              <Dropdown
                v-if="isMobileView"
                :options="bulkActions([...selections])"
              >
                <Button
                  variant="ghost"
                  icon-right="lucide-chevron-down"
                  :label="__('Actions')"
                />
              </Dropdown>
              <template v-else>
                <Button
                  v-for="action in bulkActions([...selections])"
                  :key="action.label"
                  variant="ghost"
                  :theme="action.theme"
                  :icon-left="action.icon"
                  :label="action.label"
                  @click="action.onClick"
                />
              </template>
            </template>
          </ListSelectBanner>
        </ListView>

        <div v-else-if="filtered" role="status" class="relative flex-1">
          <EmptyState
            variant="badge"
            :icon="LucideMail"
            title="No emails match these filters"
            description="Change or clear the filters to see more emails."
            :actions="[{ label: __('Clear filters'), onClick: clearFilters }]"
          />
        </div>

        <div v-else class="relative flex-1">
          <EmptyState
            variant="badge"
            :icon="LucideMailCheck"
            title="No suspended emails"
            description="Automated mail, delivery failures and mail from blocked senders show up here."
          />
        </div>

        <div
          v-if="rows.length && !emails.error"
          class="border-t px-3 py-2 sm:px-5"
        >
          <ListFooter
            :model-value="pageLength"
            :options="{
              rowCount: rows.length,
              totalCount: emails.data.total_count,
            }"
            @update:model-value="setPageLength"
            @load-more="loadMore"
          />
        </div>
      </div>

      <SuspendedEmailPanel
        v-if="openName"
        class="fixed inset-0 z-20 lg:static lg:w-[44%] lg:min-w-[26rem] lg:max-w-[40rem] lg:shrink-0 lg:border-s"
        :name="openName"
        :index="openIndex"
        :total="rows.length"
        :recovering="recovery.loading"
        :blocked-at="blockedAt"
        @move="move"
        @remove="confirmDelete([openName], true)"
        @recover="recover"
        @block="block([openName])"
        @close="openName = ''"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import EmptyState from "@/components/EmptyState.vue";
import LayoutHeader from "@/components/LayoutHeader.vue";
import SuspendedEmailPanel from "@/components/suspended-email/SuspendedEmailPanel.vue";
import { useScreenSize } from "@/composables/screen";
import { __ } from "@/translation";
import ListViewSkeleton from "@helpdesk/shared/ListViewSkeleton.vue";
import { useStorage, watchDebounced } from "@vueuse/core";
import {
  Button,
  createResource,
  dayjsLocal,
  dialog,
  Dropdown,
  Select,
  TextInput,
  toast,
  usePageMeta,
} from "frappe-ui";
import {
  ListFooter,
  ListHeader,
  ListRow,
  ListRows,
  ListSelectBanner,
  ListView,
} from "frappe-ui/experimental";
import { computed, reactive, ref } from "vue";
import LucideMail from "~icons/lucide/mail";
import LucideMailCheck from "~icons/lucide/mail-check";

interface HeldEmailRow {
  name: string;
  sender: string;
  sender_full_name: string;
  subject: string;
  creation: string;
}

const NO_FILTERS = {
  sender: "",
  subject: "",
  held_as: "",
  received: "",
};
const REASONS = [
  { label: __("Automated mail"), value: "automated" },
  { label: __("Delivery failure"), value: "bounce" },
  { label: __("Blocked sender"), value: "blocked" },
];
const PERIODS = [
  { label: __("Today"), value: "today" },
  { label: __("Last 7 days"), value: "week" },
  { label: __("Last 30 days"), value: "month" },
];

const { isMobileView } = useScreenSize();
const filters = reactive({ ...NO_FILTERS });
const hasFilters = computed(() =>
  Object.entries(NO_FILTERS).some(([key, value]) => filters[key] !== value)
);
// the "all" row is offered only once there is a choice to undo
const withAll = (value: string, label: string, options: typeof REASONS) =>
  value ? [{ label, value: "all" }, ...options] : options;
const reasonOptions = computed(() =>
  withAll(filters.held_as, __("All reasons"), REASONS)
);
const periodOptions = computed(() =>
  withAll(filters.received, __("Any time"), PERIODS)
);
const unlessAll = (value: string) => (value === "all" ? "" : value);
// whether the rows on screen are filtered; typing runs ahead of them
const filtered = ref(false);

const pageLength = useStorage("list_page_length_count+Unhandled Email", 20);
const loaded = ref(pageLength.value);
const openName = ref("");
const listView = ref();

const emails = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_emails",
  makeParams: () => ({ ...filters, page_length: loaded.value }),
  onSuccess: closeIfUnlisted,
  auto: true,
});
const rows = computed<HeldEmailRow[]>(() => emails.data?.data ?? []);
const openIndex = computed(() =>
  rows.value.findIndex((row) => row.name === openName.value)
);

const columns = computed(() => {
  const sender = { label: __("Sender"), key: "sender" };
  const received = {
    label: __("Received"),
    key: "creation",
    width: isMobileView.value ? "6.5rem" : "8rem",
    align: "right",
  };
  if (isMobileView.value)
    return [{ ...sender, width: "minmax(0, 1fr)" }, received];
  return [
    { ...sender, width: "12rem" },
    { label: __("Subject"), key: "subject", width: "minmax(0, 1fr)" },
    received,
  ];
});

const senderLabel = (row: HeldEmailRow) =>
  row.sender_full_name || row.sender || __("Unknown sender");

// the open mail may still match on a page not loaded yet
const openStillMatches = createResource({
  url: "helpdesk.api.suspended_email.get_suspended_emails",
});

function closeIfUnlisted() {
  const name = openName.value;
  if (!name || openIndex.value >= 0) return;
  if (emails.data.total_count <= rows.value.length) {
    openName.value = "";
    return;
  }
  openStillMatches.submit(
    { ...filters, name, page_length: 1 },
    {
      onSuccess(data) {
        if (!data.total_count && openName.value === name) openName.value = "";
      },
    }
  );
}

function applyFilters() {
  filtered.value = hasFilters.value;
  loaded.value = pageLength.value;
  listView.value?.selections.clear();
  emails.reload();
}
watchDebounced(filters, applyFilters, { debounce: 300 });

function clearFilters() {
  Object.assign(filters, NO_FILTERS);
  applyFilters();
}

function setPageLength(count: number) {
  pageLength.value = loaded.value = count;
  listView.value?.selections.clear();
  emails.reload();
}

function loadMore() {
  loaded.value += pageLength.value;
  emails.reload();
}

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
        ? __("This email is deleted for good. You cannot get it back.")
        : __(
            "These {0} emails are deleted for good. You cannot get them back.",
            [count]
          ),
    confirmLabel: __("Delete permanently"),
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
  if (bulkRecovery.loading) return;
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
        listView.value?.selections.clear();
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

const bulkActions = (names: string[]) => [
  {
    label: __("Recover as tickets"),
    icon: "lucide-ticket-plus",
    theme: "gray" as const,
    onClick: () => recoverMany(names),
  },
  {
    label: __("Block senders"),
    icon: "lucide-ban",
    theme: "gray" as const,
    onClick: () => block(names),
  },
  {
    label: __("Delete"),
    icon: "lucide-trash-2",
    theme: "red" as const,
    onClick: () => confirmDelete(names, false),
  },
];

function dropRows(names: string[], moveOn: boolean) {
  if (names.includes(openName.value)) {
    const next = rows.value[openIndex.value + 1];
    openName.value = (moveOn && next?.name) || "";
  }
  listView.value?.selections.clear();
  emails.reload();
}

usePageMeta(() => ({ title: __("Suspended emails") }));
</script>
