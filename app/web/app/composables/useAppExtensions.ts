import type { ShallowRef } from 'vue'
import type {
  AppEditorToolbarWidgetExtension,
  AppHeaderWidgetExtension,
  AppNavExtension,
} from '#shared/contracts/app-extensions'

interface AppExtensionsRegistry {
  navItems: ShallowRef<AppNavExtension[]>
  headerWidgets: ShallowRef<AppHeaderWidgetExtension[]>
  editorToolbarWidgets: ShallowRef<AppEditorToolbarWidgetExtension[]>
}

const registriesByApp = new WeakMap<object, AppExtensionsRegistry>()

function getRegistry(): AppExtensionsRegistry {
  const nuxtApp = useNuxtApp()
  let registry = registriesByApp.get(nuxtApp)
  if (!registry) {
    registry = {
      navItems: shallowRef<AppNavExtension[]>([]),
      headerWidgets: shallowRef<AppHeaderWidgetExtension[]>([]),
      editorToolbarWidgets: shallowRef<AppEditorToolbarWidgetExtension[]>([]),
    }
    registriesByApp.set(nuxtApp, registry)
  }
  return registry
}

function sortByOrder<T extends { order?: number }>(items: T[]): T[] {
  return [...items].sort((left, right) => (left.order ?? 100) - (right.order ?? 100))
}

export function registerAppNavItem(item: AppNavExtension): void {
  const registry = getRegistry()
  const remaining = registry.navItems.value.filter(entry => entry.id !== item.id)
  registry.navItems.value = sortByOrder([...remaining, item])
}

export function unregisterAppNavItem(id: string): void {
  const registry = getRegistry()
  registry.navItems.value = registry.navItems.value.filter(entry => entry.id !== id)
}

export function registerHeaderWidget(widget: AppHeaderWidgetExtension): void {
  const registry = getRegistry()
  const normalized: AppHeaderWidgetExtension = {
    ...widget,
    component: markRaw(widget.component),
  }
  const remaining = registry.headerWidgets.value.filter(entry => entry.id !== widget.id)
  registry.headerWidgets.value = sortByOrder([...remaining, normalized])
}

export function unregisterHeaderWidget(id: string): void {
  const registry = getRegistry()
  registry.headerWidgets.value = registry.headerWidgets.value.filter(entry => entry.id !== id)
}

export function registerEditorToolbarWidget(widget: AppEditorToolbarWidgetExtension): void {
  const registry = getRegistry()
  const normalized: AppEditorToolbarWidgetExtension = {
    ...widget,
    component: markRaw(widget.component),
  }
  const remaining = registry.editorToolbarWidgets.value.filter(entry => entry.id !== widget.id)
  registry.editorToolbarWidgets.value = sortByOrder([...remaining, normalized])
}

export function unregisterEditorToolbarWidget(id: string): void {
  const registry = getRegistry()
  registry.editorToolbarWidgets.value = registry.editorToolbarWidgets.value.filter(entry => entry.id !== id)
}

export function useAppExtensions() {
  const registry = getRegistry()

  const navItems = computed(() =>
    registry.navItems.value.filter(item => (item.visible ? item.visible() : true)),
  )

  const landingCards = computed(() =>
    registry.navItems.value
      .filter(item => Boolean(item.landingCard) && (item.visible ? item.visible() : true))
      .sort((left, right) =>
        (left.landingCard?.order ?? left.order ?? 100) - (right.landingCard?.order ?? right.order ?? 100),
      ),
  )

  const headerWidgets = computed(() => registry.headerWidgets.value)
  const editorToolbarWidgets = computed(() => registry.editorToolbarWidgets.value)

  return {
    navItems,
    landingCards,
    headerWidgets,
    editorToolbarWidgets,
    registerAppNavItem,
    unregisterAppNavItem,
    registerHeaderWidget,
    unregisterHeaderWidget,
    registerEditorToolbarWidget,
    unregisterEditorToolbarWidget,
  }
}
