import type { CmsGroupDto } from '../types/cms'

export const MAX_GROUP_DEPTH = 5

export function buildGroupMaps(groups: CmsGroupDto[]): {
  byId: Map<number, CmsGroupDto>
  childrenByParentId: Map<number | null, CmsGroupDto[]>
} {
  const byId = new Map<number, CmsGroupDto>()
  const childrenByParentId = new Map<number | null, CmsGroupDto[]>()

  for (const group of groups) {
    byId.set(group.id, group)
    const list = childrenByParentId.get(group.parentId) ?? []
    list.push(group)
    childrenByParentId.set(group.parentId, list)
  }

  return { byId, childrenByParentId }
}

export function buildGroupPath(byId: Map<number, CmsGroupDto>, groupId: number): string {
  const parts: string[] = []
  let cursor: number | null = groupId
  const visited = new Set<number>()

  while (cursor !== null && !visited.has(cursor)) {
    visited.add(cursor)
    const entry = byId.get(cursor)
    if (!entry)
      break
    parts.unshift(entry.title)
    cursor = entry.parentId
  }

  return parts.join(' / ')
}

export function collectDescendantIds(
  childrenByParentId: Map<number | null, CmsGroupDto[]>,
  groupId: number,
): Set<number> {
  const result = new Set<number>()
  const queue = [...(childrenByParentId.get(groupId) ?? [])]

  while (queue.length > 0) {
    const current = queue.shift()!
    if (result.has(current.id))
      continue
    result.add(current.id)
    queue.push(...(childrenByParentId.get(current.id) ?? []))
  }

  return result
}

export function computeSubtreeHeight(
  childrenByParentId: Map<number | null, CmsGroupDto[]>,
  groupId: number,
): number {
  const children = childrenByParentId.get(groupId) ?? []
  if (children.length === 0)
    return 1
  return 1 + Math.max(...children.map(child => computeSubtreeHeight(childrenByParentId, child.id)))
}
