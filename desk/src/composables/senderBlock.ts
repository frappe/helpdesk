import { __ } from "@/translation";
import { createResource, toast } from "frappe-ui";

/** Block or unblock an email address; `onChange` runs once the server has done it. */
export function useSenderBlock(onChange: () => void) {
  const blocking = createResource({
    url: "helpdesk.api.suspended_email.block",
  });
  const unblocking = createResource({
    url: "helpdesk.api.suspended_email.unblock",
  });

  function block(address: string) {
    blocking.submit(
      { address },
      {
        onSuccess() {
          onChange();
          toast.success(__("{0} blocked", [address]));
        },
      }
    );
  }

  function unblock(address: string) {
    unblocking.submit(
      { address },
      {
        onSuccess() {
          onChange();
          toast.success(__("{0} unblocked", [address]));
        },
      }
    );
  }

  return { blocking, unblocking, block, unblock };
}
