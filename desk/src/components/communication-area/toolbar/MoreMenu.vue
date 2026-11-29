<template>
  <Dropdown :options="options">
    <Button
      variant="ghost"
      size="sm"
      :label="__('More formatting')"
      :tooltip="__('More formatting')"
    >
      <template #icon><LucideEllipsis class="size-4" /></template>
    </Button>
  </Dropdown>
</template>

<script setup lang="ts">
import { ClearFormatting } from "@/components/editor/config";
import { __ } from "@/translation";
import { Button, Dropdown } from "frappe-ui";
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  Blockquote,
  H2,
  H3,
  H4,
  InsertTable,
  InsertVideo,
  Paragraph,
  Strike,
  type CommandMenuItem,
  type TiptapEditor,
} from "frappe-ui/editor";
import LucideAlignLeft from "~icons/lucide/align-left";
import LucideEllipsis from "~icons/lucide/ellipsis";
import LucideHeading from "~icons/lucide/heading";
import { runInEditor } from "./runInEditor";

/** The formatting an agent rarely needs, kept one menu away from the toolbar. */
const props = defineProps<{ editor: TiptapEditor }>();

function option(item: CommandMenuItem) {
  return {
    label: __(item.label),
    icon: item.icon,
    onClick: () => runInEditor(props.editor, item.action),
  };
}

const options = [
  {
    label: __("Text style"),
    icon: LucideHeading,
    submenu: [Paragraph, H2, H3, H4].map(option),
  },
  {
    label: __("Align"),
    icon: LucideAlignLeft,
    submenu: [AlignLeft, AlignCenter, AlignRight].map(option),
  },
  ...[Strike, Blockquote, InsertVideo, InsertTable, ClearFormatting].map(
    option
  ),
];
</script>
