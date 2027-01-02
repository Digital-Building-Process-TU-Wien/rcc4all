export interface FlowPoint {
  x: number
  y: number
}

export interface VisibleFlowBounds {
  minX: number
  maxX: number
  minY: number
  maxY: number
}

const NODE_WIDTH = 240
const NODE_HEIGHT = 80
const GAP_X = 40
const GAP_Y = 30

function overlaps(position: FlowPoint, existing: FlowPoint[]): boolean {
  return existing.some(point =>
    Math.abs(point.x - position.x) < NODE_WIDTH
    && Math.abs(point.y - position.y) < NODE_HEIGHT,
  )
}

/**
 * Pick a free position inside the currently visible flow area, starting near
 * the center and scanning right/down before wrapping through the bounds.
 */
export function findVisibleNodePosition(
  existingPositions: FlowPoint[],
  bounds: VisibleFlowBounds,
  preferredCenter?: FlowPoint,
): { position: FlowPoint, needsFit: boolean } {
  const minX = bounds.minX + 16
  const maxX = Math.max(minX, bounds.maxX - NODE_WIDTH - 16)
  const minY = bounds.minY + 16
  const maxY = Math.max(minY, bounds.maxY - NODE_HEIGHT - 16)

  const centerX = preferredCenter?.x ?? (bounds.minX + bounds.maxX) / 2 - NODE_WIDTH / 2
  const centerY = preferredCenter?.y ?? (bounds.minY + bounds.maxY) / 2 - NODE_HEIGHT / 2

  const startX = Math.min(Math.max(centerX, minX), maxX)
  const startY = Math.min(Math.max(centerY, minY), maxY)

  const columns = Math.max(1, Math.floor((maxX - startX) / (NODE_WIDTH + GAP_X)) + 1)
  const rows = Math.max(1, Math.floor((maxY - startY) / (NODE_HEIGHT + GAP_Y)) + 1)

  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < columns; col++) {
      const candidate = {
        x: startX + col * (NODE_WIDTH + GAP_X),
        y: startY + row * (NODE_HEIGHT + GAP_Y),
      }
      if (!overlaps(candidate, existingPositions))
        return { position: candidate, needsFit: false }
    }
  }

  // Visible area is full: place below the existing content and let the caller fit.
  const lowestY = existingPositions.length
    ? Math.max(...existingPositions.map(point => point.y)) + NODE_HEIGHT + GAP_Y
    : startY
  return {
    position: { x: minX, y: Math.max(lowestY, minY) },
    needsFit: true,
  }
}
