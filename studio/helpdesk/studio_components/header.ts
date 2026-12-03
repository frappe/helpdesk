import { computed } from 'vue'
import CustomActions from '@helpdesk/shared/CustomActions.vue'
import { ROUTES } from '@helpdesk/shared/portalRoutes'
import { __ } from '@helpdesk/shared/translation'
import { useKnowledgeBaseHeader } from '@app/composables/useKnowledgeBaseHeader'
import { navigateTo } from '@app/stores/router'
import { useSession } from '@app/stores/session'
import { accountMenuOptions, themeIcon, toggleTheme } from '@app/stores/settings'

export default {
  props: {
    crumb: String,
    parentCrumb: String,
    parentRoute: null,
    currentView: null,
    viewOptions: null,
    viewActions: null,
    viewLabel: String,
    drawerToggle: String,
    drawerLabel: String,
    knowledgeBase: {
      type: Boolean,
      meta: { description: 'Adds the knowledge base links, theme toggle, form script actions and Raise a ticket.' },
    },
    actions: { type: Array, default: () => [] },
    actionLabel: { type: String, meta: { description: 'The main button. The page handles its `action` event.' } },
    actionIcon: { type: String, default: 'lucide-plus' },
    hideActions: { type: Boolean, meta: { description: 'Hides Log in and the main button.' } },
  },
  emits: ['action', 'toggleDrawer'],
  setup(props, { emit }) {
    const session = useSession()
    const knowledgeBase = props.knowledgeBase ? useKnowledgeBaseHeader() : null

    // Empty hides the button.
    const pageActionLabel = computed(() => {
      if (props.hideActions) return ''
      return props.actionLabel || knowledgeBase?.raiseTicketLabel.value || ''
    })

    function onPageAction() {
      if (props.actionLabel) emit('action')
      else navigateTo(ROUTES.newTicket())
    }

    return {
      CustomActions,
      t: __,
      brandLogo: session.brandLogo,
      brandName: session.brandName,
      signIn: session.signIn,
      showLogin: computed(() => session.isGuest.value && !props.hideActions),
      accountMenuOptions: knowledgeBase?.menuOptions || accountMenuOptions,
      customActions: knowledgeBase?.customActions || computed(() => props.actions),
      headerLinks: knowledgeBase?.headerLinks || [],
      themeIcon: knowledgeBase ? themeIcon : '',
      toggleTheme,
      pageActionLabel,
      onPageAction,
      toggleDrawer: () => emit('toggleDrawer'),
    }
  },
}
