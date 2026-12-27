import type { WorkflowDefinition } from '~/schemas'
import { BCF_PLACEHOLDER_AUTHOR, BCF_PLACEHOLDER_FILENAME, BCF_PLACEHOLDER_PROJECT } from './bcf-defaults'

export interface StarterTemplate {
  id: string
  nameKey: string
  descriptionKey: string
  workflow: WorkflowDefinition
}

const AUTO_TITLE = '{class_name} {name} failed {check_parameter}'
const AUTO_DESCRIPTION = 'Element #{id} failed because {failure_reason}'

interface StarterOptions {
  id: string
  entityType: string
  propertySet: string
  propertyName: string
  condition: 'is_filled' | 'is_true' | 'le'
  expectedValue?: string
}

function buildStarterWorkflow(options: StarterOptions): WorkflowDefinition {
  return {
    files: [],
    nodes: [
      {
        id: 'model',
        type: 'file_input',
        label: 'IFC',
        position: { x: 0, y: 0 },
        settings: { slug: 'main' },
      },
      {
        id: 'filter',
        type: 'ifc_element_filter',
        label: options.entityType,
        position: { x: 260, y: 0 },
        settings: {
          filter_rows: [
            {
              mode: 'include',
              entity_type: options.entityType,
              predefined_type: '',
              property_set: '',
              property_name: '',
              operator: '==',
              value: '',
            },
          ],
        },
        input_bindings: { model_slug: 'model.model_slug' },
      },
      {
        id: 'check',
        type: 'loi_check',
        label: `${options.propertyName}`,
        position: { x: 520, y: 0 },
        settings: {
          rows: [
            {
              entity_type: options.entityType,
              property_set: options.propertySet,
              property_name: options.propertyName,
              condition: options.condition,
              expected_value: options.expectedValue ?? '',
              allowed_values: [],
              range_min: '',
              range_max: '',
              inclusive_min: true,
              inclusive_max: true,
            },
          ],
        },
        input_bindings: { express_ids: 'filter.express_ids' },
      },
      {
        id: 'bcf',
        type: 'bcf_output',
        label: 'BCF',
        position: { x: 780, y: 0 },
        settings: {
          mode: 'auto',
          title_template: AUTO_TITLE,
          description_template: AUTO_DESCRIPTION,
          project_name: BCF_PLACEHOLDER_PROJECT,
          author: BCF_PLACEHOLDER_AUTHOR,
          topic_type: 'Model Check',
          topic_status: 'Open',
          output_filename: BCF_PLACEHOLDER_FILENAME,
          included_elements: 'failed',
        },
        input_bindings: { elements: 'check.elements' },
      },
    ],
    edges: [
      { source: 'model', target: 'filter' },
      { source: 'filter', target: 'check' },
      { source: 'check', target: 'bcf' },
    ],
  }
}

export const STARTER_TEMPLATES: StarterTemplate[] = [
  {
    id: 'requiredProperty',
    nameKey: 'templates.builtIn.requiredProperty.name',
    descriptionKey: 'templates.builtIn.requiredProperty.description',
    workflow: buildStarterWorkflow({
      id: 'requiredProperty',
      entityType: 'IFCWALL',
      propertySet: 'Pset_WallCommon',
      propertyName: 'Reference',
      condition: 'is_filled',
    }),
  },
  {
    id: 'wallFireRating',
    nameKey: 'templates.builtIn.wallFireRating.name',
    descriptionKey: 'templates.builtIn.wallFireRating.description',
    workflow: buildStarterWorkflow({
      id: 'wallFireRating',
      entityType: 'IFCWALL',
      propertySet: 'Pset_WallCommon',
      propertyName: 'FireRating',
      condition: 'is_filled',
    }),
  },
  {
    id: 'wallLoadBearing',
    nameKey: 'templates.builtIn.wallLoadBearing.name',
    descriptionKey: 'templates.builtIn.wallLoadBearing.description',
    workflow: buildStarterWorkflow({
      id: 'wallLoadBearing',
      entityType: 'IFCWALL',
      propertySet: 'Pset_WallCommon',
      propertyName: 'LoadBearing',
      condition: 'is_true',
    }),
  },
  {
    id: 'doorSelfClosing',
    nameKey: 'templates.builtIn.doorSelfClosing.name',
    descriptionKey: 'templates.builtIn.doorSelfClosing.description',
    workflow: buildStarterWorkflow({
      id: 'doorSelfClosing',
      entityType: 'IFCDOOR',
      propertySet: 'Pset_DoorCommon',
      propertyName: 'SelfClosing',
      condition: 'is_true',
    }),
  },
  {
    id: 'windowThermalTransmittance',
    nameKey: 'templates.builtIn.windowThermalTransmittance.name',
    descriptionKey: 'templates.builtIn.windowThermalTransmittance.description',
    workflow: buildStarterWorkflow({
      id: 'windowThermalTransmittance',
      entityType: 'IFCWINDOW',
      propertySet: 'Pset_WindowCommon',
      propertyName: 'ThermalTransmittance',
      condition: 'le',
      expectedValue: '1.4',
    }),
  },
]

export function getStarterTemplate(id: string | null | undefined): StarterTemplate | undefined {
  if (!id)
    return undefined
  return STARTER_TEMPLATES.find(template => template.id === id)
}

/** Clone a starter workflow so editing it cannot mutate the shipped definition. */
export function cloneStarterWorkflow(template: StarterTemplate): WorkflowDefinition {
  return JSON.parse(JSON.stringify(template.workflow)) as WorkflowDefinition
}
