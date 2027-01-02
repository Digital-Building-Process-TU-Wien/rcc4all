import type { Node } from '@vue-flow/core'
import type { NodeData } from '~/utils/nodes'
import { useFlowStore } from '@/stores/flow'
import { getNodeOutputs } from '~/schemas'

export interface BindingOption {
  id: string
  label: string
  nodeName: string
  node: Node<NodeData>
  outputs: string[]
}

export function useFlowGraph() {
  const store = useFlowStore()

  function getAncestorNodes(targetNodeId: string): Node[] {
    const ancestors = new Set<string>()
    const queue = [targetNodeId]

    const incoming: Record<string, Set<string>> = {}
    function addIncoming(targetId: string, sourceId: string) {
      if (!incoming[targetId])
        incoming[targetId] = new Set()
      incoming[targetId]!.add(sourceId)
    }

    for (const edge of store.edges)
      addIncoming(edge.target, edge.source)

    for (const node of store.nodes) {
      const bindings = (node.data?.input_bindings ?? {}) as Record<string, string>
      for (const reference of Object.values(bindings)) {
        const [sourceId] = reference.split('.')
        if (sourceId && sourceId !== node.id)
          addIncoming(node.id, sourceId)
      }
    }

    while (queue.length > 0) {
      const currentId = queue.shift()!
      for (const sourceId of incoming[currentId] ?? []) {
        if (!ancestors.has(sourceId)) {
          ancestors.add(sourceId)
          queue.push(sourceId)
        }
      }
    }

    return store.nodes.filter(node => ancestors.has(node.id))
  }

  function getBindingOptions(targetNodeId: string): BindingOption[] {
    // Any other node can be a source. InputBindingRow filters by compatible
    // outputs and checks for cycles before writing the binding/edge.
    return store.nodes
      .filter(node => node.id !== targetNodeId)
      .map(node => ({
        id: node.id,
        label: node.data.label,
        nodeName: node.data.nodeName,
        node: node as Node<NodeData>,
        outputs: getNodeOutputs(node),
      }))
      .sort((a, b) => a.label.localeCompare(b.label))
  }

  return {
    getAncestorNodes,
    getBindingOptions,
  }
}
