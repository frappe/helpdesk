import { useConfigStore } from "@/stores/config";
import { computed } from "vue";

/**
 * Whether the session user has the permission on the doctype, as the role
 * permissions give it. Add new doctypes to `PERMISSION_DOCTYPES` in
 * `helpdesk/api/config.py`.
 */
export function usePermission(
  doctype: string,
  ptype: "create" | "write" | "delete"
) {
  const configStore = useConfigStore();
  return computed(() =>
    Boolean(configStore.config.permissions?.[doctype]?.[ptype])
  );
}
