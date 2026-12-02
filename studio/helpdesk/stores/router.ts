import { shallowRef } from 'vue'

// Bound once by router.ts; the editor has none.
const router = shallowRef<any>(null)

export function bindRouter(value: unknown) {
  router.value = value
}

export function getRouter() {
  return router.value
}

export function currentRoute() {
  return router.value?.currentRoute.value || {}
}

export function navigateTo(location: unknown, { replace = false } = {}) {
  return replace ? router.value?.replace(location) : router.value?.push(location)
}

export function afterEachRoute(handler: (to: any) => void) {
  router.value?.afterEach(handler)
}

export function navigateBack() {
  return router.value?.back()
}

export function previousLocation(): string | null {
  const previous = router.value?.options?.history?.state?.back
  return typeof previous === 'string' ? previous : null
}
