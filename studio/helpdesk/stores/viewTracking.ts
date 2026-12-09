import { useSession } from './session'

const MAKE_VIEW_LOG = '/api/method/frappe.website.doctype.web_page_view.web_page_view.make_view_log'

/**
 * Logs this page load in frappe's Web Page View, as frappe's own website pages do,
 * when the site turns on view tracking. A row is a landing: navigation inside the
 * portal is not logged. Agents are not logged.
 */
export async function logLanding() {
  if (!window.boot?.enable_view_tracking || navigator.doNotTrack === '1') return
  // make_view_log reads the page from the Referer, and the router may change the URL first
  const page = location.href
  const session = useSession()
  await session.loadSession()
  if (!session.config.value || session.isAgent.value) return
  const fingerprint = await import(/* @vite-ignore */ '/assets/frappe/js/lib/fingerprintjs.js')
  const { visitorId } = await (await fingerprint.load()).get()
  const params = new URLSearchParams(location.search)
  fetch(MAKE_VIEW_LOG, {
    method: 'POST',
    keepalive: true,
    referrer: page,
    headers: { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': window.csrf_token },
    body: JSON.stringify({
      referrer: document.referrer,
      user_tz: Intl.DateTimeFormat().resolvedOptions().timeZone,
      source: params.get('utm_source'),
      medium: params.get('utm_medium'),
      campaign: params.get('utm_campaign'),
      content: params.get('utm_content'),
      visitor_id: visitorId,
    }),
  })
}
