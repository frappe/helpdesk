import { createResource } from "frappe-ui";
import { computed } from "vue";

const resources: Record<string, any> = {};

/**
 * Whether the session user has the permission on the doctype, as the role
 * permissions give it. Each answer is fetched once per session.
 */
export function usePermission(doctype: string, ptype: string) {
  const key = `${doctype}|${ptype}`;
  resources[key] ??= createResource({
    url: "frappe.client.has_permission",
    // an empty docname checks the doctype
    params: { doctype, docname: "", perm_type: ptype },
    auto: true,
  });
  const resource = resources[key];
  return computed(() => Boolean(resource.data?.has_permission));
}
