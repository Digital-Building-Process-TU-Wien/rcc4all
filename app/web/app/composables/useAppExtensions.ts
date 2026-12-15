import type {
  AppEditorToolbarWidgetExtension,
  AppHeaderWidgetExtension,
  AppNavExtension,
} from '#shared/contracts/app-extensions'

const registeredNavItems = shallowRef<AppNavExtension[]>([])
const registeredHeaderWidgets = shallowRef<AppHeaderWidgetExtension[]>([])
const registeredEditorToolbarWidgets = shallowRef<AppEditorToolbarWidgetExtension[]>([])

function sortByOrder<T extends { order?: number }>(items: T[]): T[] {
  return [...items].sort((left, right) => (left.order ?? 100) - (right.order ?? 100))
}

export function registerAppNavItem(item: AppNavExtension): void {
  const remaining = registeredNavItems.value.filter(entry => entry.id !== item.id)
  registeredNavItems.value = sortByOrder([...remaining, item])
}

export function unregisterAppNavItem(id: string): void {
  registeredNavItems.value = registeredNavItems.value.filter(entry => entry.id !== id)
}

export function registerHeaderWidget(widget: AppHeaderWidgetExtension): void {
  const normalized: AppHeaderWidgetExtension = {
    ...widget,
    component: markRaw(widget.component),
  }
  const remaining = registeredHeaderWidgets.value.filter(entry => entry.id !== widget.id)
  registeredHeaderWidgets.value = sortByOrder([...remaining, normalized])
}

export function unregisterHeaderWidget(id: string): void {
  registeredHeaderWidgets.value = registeredHeaderWidgets.value.filter(entry => entry.id !== id)
}

export function registerEditorToolbarWidget(widget: AppEditorToolbarWidgetExtension): void {
  const normalized: AppEditorToolbarWidgetExtension = {
    ...widget,
    component: markRaw(widget.component),
  }
  const remaining = registeredEditorToolbarWidgets.value.filter(entry => entry.id !== widget.id)
  registeredEditorToolbarWidgets.value = sortByOrder([...remaining, normalized])
}

export function unregisterEditorToolbarWidget(id: string): void {
  registeredEditorToolbarWidgets.value = registeredEditorToolbarWidgets.value.filter(entry => entry.id !== id)
}

export function useAppExtensions() {
  const navItems = computed(() =>
    registeredNavItems.value.filter(item => (item.visible ? item.visible() : true)),
  )

  const landingCards = computed(() =>
    registeredNavItems.value
      .filter(item => Boolean(item.landingCard) && (item.visible ? item.visible() : true))
      .sort((left, right) =>
        (left.landingCard?.order ?? left.order ?? 100) - (right.landingCard?.order ?? right.order ?? 100),
      ),
  )

  const headerWidgets = computed(() => registeredHeaderWidgets.value)
  const editorToolbarWidgets = computed(() => registeredEditorToolbarWidgets.value)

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
