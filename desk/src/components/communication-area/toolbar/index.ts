import { Bold, InsertImage, InsertLink, Italic } from "frappe-ui/editor";
import type { MenuItem } from "frappe-ui/editor";
import { markRaw } from "vue";
import ListMenu from "./ListMenu.vue";
import MoreMenu from "./MoreMenu.vue";

/** The tools an agent reaches for on most replies; the rest sit under More. */
export const composerToolbar: MenuItem[] = [
  Bold,
  Italic,
  InsertLink,
  { label: "List", action: () => {}, component: markRaw(ListMenu) },
  InsertImage,
  { label: "More formatting", action: () => {}, component: markRaw(MoreMenu) },
];
