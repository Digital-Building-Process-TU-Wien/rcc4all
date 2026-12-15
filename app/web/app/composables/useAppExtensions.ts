import type { ShallowRef } from 'vue'
import type { AppNavExtension, AppWidgetExtension } from '#shared/contracts/app-extensions'

interface AppExtensionsRegistry {
  navItems: ShallowRef<AppNavExtension[]>
  headerWidgets: ShallowRef<AppWidgetExtension[]>
  editorToolbarWidgets: ShallowRef<AppWidgetExtension[]>
}

const registriesByApp = new WeakMap<object, AppExtensionsRegistry>()

function getRegistry(): AppExtensionsRegistry {
  const nuxtApp = useNuxtApp()
  let registry = registriesByApp.get(nuxtApp)
  if (!registry) {
    registry = {
      navItems: shallowRef<AppNavExtension[]>([]),
      headerWidgets: shallowRef<AppWidgetExtension[]>([]),
      editorToolbarWidgets: shallowRef<AppWidgetExtension[]>([]),
    }
    registriesByApp.set(nuxtApp, registry)
  }
  return registry
}

function upsertById<T extends { id: string }>(list: ShallowRef<T[]>, item: T): void {
  list.value = [...list.value.filter(entry => entry.id !== item.id), item]
}

export function registerAppNavItem(item: AppNavExtension): void {
  upsertById(getRegistry().navItems, item)
}

export function registerHeaderWidget(widget: AppWidgetExtension): void {
  upsertById(getRegistry().headerWidgets, { ...widget, component: markRaw(widget.component) })
}

export function registerEditorToolbarWidget(widget: AppWidgetExtension): void {
  upsertById(getRegistry().editorToolbarWidgets, { ...widget, component: markRaw(widget.component) })
}

export function useAppExtensions() {
  const registry = getRegistry()

  const navItems = computed(() =>
    registry.navItems.value.filter(item => (item.visible ? item.visible() : true)),
  )

  const landingCards = computed(() =>
    navItems.value.filter(item => Boolean(item.landingCard)),
  )

  return {
    navItems,
    landingCards,
    headerWidgets: computed(() => registry.headerWidgets.value),
    editorToolbarWidgets: computed(() => registry.editorToolbarWidgets.value),
    registerAppNavItem,
    registerHeaderWidget,
    registerEditorToolbarWidget,
  }
}
