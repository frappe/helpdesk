<template>
  <TagPicker
    v-if="ticket.doc?.name"
    v-model:open="open"
    doctype="HD Ticket"
    :docname="ticket.doc.name"
    app="helpdesk"
    :tags="ticket.doc._user_tags ?? ''"
    @change="onChange"
  >
    <template #search-suffix="{ query }">
      <ShortcutKey v-if="!query" keys="G" />
    </template>
  </TagPicker>
</template>

<script setup lang="ts">
import { useTags, type Tag } from "@/composables/useTags";
import { reloadTicketFeed, setTicketTags } from "@/composables/useTicket";
import { capture } from "@/telemetry";
import { TicketSymbol } from "@/types";
import { parseTags, TagPicker } from "@framework/ui/Tag";
import ShortcutKey from "@helpdesk/shared/ShortcutKey.vue";
import { useShortcut } from "@helpdesk/shared/shortcuts";
import { inject, ref } from "vue";

const ticket = inject(TicketSymbol)!;
const open = ref(false);

useShortcut("g", () => (open.value = true));

// The picker saves through frappe's API, which sends no telemetry and does not
// touch this doc, so the doc, the feed and the event are updated here.
function onChange(tags: string[]) {
  const before = new Set(parseTags(ticket.value.doc._user_tags));
  if (tags.some((tag) => !before.has(tag))) capture("ticket_tag_applied");
  setTicketTags(ticket.value.doc.name, tags.join(","));
  reloadTicketFeed(ticket.value.doc.name);

  // The shared list feeds the saved reply tag chip; a tag made here is not in it yet.
  const { tagListResource } = useTags();
  const known = tagListResource.data as Tag[] | undefined;
  if (known && tags.some((tag) => !known.some((r) => r.name === tag)))
    tagListResource.reload();
}
</script>
