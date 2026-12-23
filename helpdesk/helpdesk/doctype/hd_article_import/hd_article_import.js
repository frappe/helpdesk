const API = "helpdesk.api.article_import";

frappe.ui.form.on("HD Article Import", {
  refresh(frm) {
    if (frm.is_new() || !frm.perm[0].write) return;
    if (["Queued", "Syncing"].includes(frm.doc.status))
      add_button(frm, __("Stop sync"), "cancel_crawl");
    else add_button(frm, __("Sync"), "start_crawl");
  },
});

function add_button(frm, label, method) {
  frm.add_custom_button(label, () =>
    frappe
      .xcall(`${API}.${method}`, { article_import: frm.doc.name })
      .then(() => frm.reload_doc())
  );
}
