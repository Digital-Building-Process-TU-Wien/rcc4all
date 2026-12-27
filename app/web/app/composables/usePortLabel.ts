const SNAKE_BOUNDARY_RE = /_([a-z0-9])/g

export function nodeNameToI18nKey(nodeName: string): string {
  return nodeName.replace(SNAKE_BOUNDARY_RE, (_, char: string) => char.toUpperCase())
}

export function resolvePortLabel(
  nodeName: string | undefined,
  portName: string,
  t: (key: string) => string,
  te: (key: string) => boolean,
  fallback?: string,
): string {
  if (nodeName) {
    const nodeSpecificKey = `node.${nodeNameToI18nKey(nodeName)}.ports.${portName}`
    if (te(nodeSpecificKey))
      return t(nodeSpecificKey)
  }

  const sharedKey = `ports.${portName}`
  if (te(sharedKey))
    return t(sharedKey)

  return fallback ?? portName
}

export function resolvePortHint(
  nodeName: string | undefined,
  portName: string,
  t: (key: string) => string,
  te: (key: string) => boolean,
): string {
  if (!nodeName)
    return ''

  const hintKey = `node.${nodeNameToI18nKey(nodeName)}.portHints.${portName}`
  return te(hintKey) ? t(hintKey) : ''
}

export function usePortLabel() {
  const { t, te } = useI18n()

  function getPortLabel(nodeName: string | undefined, portName: string, fallback?: string): string {
    return resolvePortLabel(nodeName, portName, t, te, fallback)
  }

  function getPortHint(nodeName: string | undefined, portName: string): string {
    return resolvePortHint(nodeName, portName, t, te)
  }

  return {
    getPortLabel,
    getPortHint,
  }
}
