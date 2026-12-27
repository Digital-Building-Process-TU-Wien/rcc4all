import type { SchemaNodeType } from '~/schemas'

export type PipePortFlowCheckNode = SchemaNodeType<'pipe_port_flow_check'>
export type PipePortFlowCheckSettings = NonNullable<PipePortFlowCheckNode['data']['settings']>
export type FlowDirection = PipePortFlowCheckSettings['flow_direction']

export const FLOW_DIRECTION_OPTIONS: Array<{ value: FlowDirection, labelKey: string }> = [
  { value: 'rising', labelKey: 'node.pipePortFlowCheck.rising' },
  { value: 'falling', labelKey: 'node.pipePortFlowCheck.falling' },
]
