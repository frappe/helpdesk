# WhatsApp is an optional app

Helpdesk talks WhatsApp through the whatsapp app (github.com/frappe/whatsapp), but most sites never install it, so it is not a hard dependency. Python imports from whatsapp stay inside functions that run only after `is_whatsapp_installed()` (`frappe.get_installed_apps()`), and the desk shows WhatsApp screens only when `isWhatsAppInstalled()` finds `whatsapp` in `window.apps`.

The WhatsApp screens come from the whatsapp app's `ui/src`, imported as `@whatsapp/ui`. Helpdesk always builds them, from source, with its own Vite and Tailwind setup (`desk/whatsapp-ui.js`): it uses the sibling `apps/whatsapp` checkout when there is one, else it clones whatsapp into `desk/.cache/whatsapp`. Building from source rather than a stub keeps one bundle for every site, since Frappe Cloud may build Helpdesk before whatsapp is installed or without it.

The whatsapp versions Helpdesk works with live in `pyproject.toml` under `[tool.bench.optional-frappe-dependencies]`. Frappe Cloud checks an installed whatsapp against that range and refuses an incompatible one; a bench without whatsapp is not checked. The build reads the same range: a `-dev` minimum clones whatsapp `develop` (fetched again on every build, since a branch moves), a released minimum clones its tag, so the screens a site gets match the versions it may install.

Helpdesk `develop` pairs with whatsapp `develop` (`>=2.0.0-dev,<3.0.0`). The `version-16` and `version-15` branches pair with released 1.x tags (`>=1.7.0,<2.0.0`).

A ticket stores no WA Account. Its messages already hold it, and one ticket has messages on one Business Number only, so the customer's last message gives it. A field is worth adding only when a site needs assignment rules, SLA conditions or reports by number.

## Consequences

- A whatsapp release that breaks Helpdesk needs a new upper bound in `pyproject.toml`, on every Helpdesk branch it reaches.
- Raising the minimum also changes which whatsapp source the build clones on a bench without whatsapp.
- A build with no sibling checkout needs network access to GitHub.
