import { createResource } from "frappe-ui";
import { computed } from "vue";

const resources: Record<string, any> = {};

/**
 * Whether the session user has the permission on the document, or on the
 * doctype when `name` is left out. Each answer is fetched once per session.
 */
export function usePermission(doctype: string, ptype: string, name = "") {
  const key = [doctype, name, ptype].join("|");
  resources[key] ??= createResource({
    url: "frappe.client.has_permission",
    params: { doctype, docname: name, perm_type: ptype },
    auto: true,
  });
  const resource = resources[key];
  return computed(() => Boolean(resource.data?.has_permission));
}
