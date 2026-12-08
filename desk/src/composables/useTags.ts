import type { TagRecord } from "@framework/ui/Tag";
import { createResource } from "frappe-ui";

export type Tag = TagRecord;

let tagListResource: ReturnType<typeof createResource> | undefined;

/** Shared list of helpdesk tags, fetched once. The ticket sidebar edits
 * tags through the framework TagPicker. */
export function useTags() {
  tagListResource ??= createResource({
    url: "frappe.desk.doctype.tag.tag.get_tags_for_app",
    method: "GET",
    params: { app: "helpdesk" },
    cache: ["Tags", "Helpdesk"],
    auto: true,
  });

  return { tagListResource };
}

/** Reloads the shared list when it is loaded and lacks one of `tags`; an unloaded list loads fresh on first use. */
export function reloadTagsIfMissing(tags: string[]) {
  const known = tagListResource?.data as Tag[] | undefined;
  if (known && tags.some((tag) => !known.some((r) => r.name === tag)))
    tagListResource!.reload();
}
