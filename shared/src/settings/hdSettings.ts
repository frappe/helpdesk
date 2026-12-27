import { createDocumentResource, getCachedDocumentResource } from "frappe-ui";

const HD_SETTINGS = "HD Settings";

/** The one HD Settings document the settings screens share. A second resource for it would fetch it again. */
export function getHdSettings() {
  return (
    getCachedDocumentResource(HD_SETTINGS, HD_SETTINGS) ||
    createDocumentResource({ doctype: HD_SETTINGS, name: HD_SETTINGS })
  );
}
