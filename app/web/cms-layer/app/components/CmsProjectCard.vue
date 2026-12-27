<script setup lang="ts">
import type { CmsProjectDto } from '../../shared/types/cms'

defineProps<{
  project: CmsProjectDto
  canOpenEditor?: boolean
  mutating?: boolean
}>()

const emit = defineEmits<{
  softDelete: [project: CmsProjectDto]
  restore: [project: CmsProjectDto]
  hardDelete: [project: CmsProjectDto]
  selectGroup: [groupId: number]
}>()

const cms = useCms()
const { t, locale } = useI18n()

function formatDate(value: string): string {
  return formatCmsDate(value, locale.value)
}

function editorRoute(project: CmsProjectDto) {
  return {
    path: '/node-demo',
    query: {
      project: String(project.id),
      projectTitle: project.title,
    },
  }
}
</script>

<template>
  <UCard class="group relative flex flex-col transition-colors hover:border-primary/40">
    <div class="flex h-full flex-col gap-3">
      <div class="flex flex-wrap items-center gap-2">
        <UBadge
          color="neutral"
          variant="subtle"
          size="sm"
          icon="i-lucide-folder"
        >
          {{ project.groupTitle || `#${project.groupId}` }}
        </UBadge>
        <UBadge v-if="project.deletedAt" color="warning" variant="subtle" size="sm">
          {{ t('projects.inTrashBadge') }}
        </UBadge>
      </div>

      <h2 class="text-lg font-semibold leading-snug text-highlighted">
        <NuxtLink
          :to="`/projects/${project.id}/files`"
          class="after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          {{ project.title }}
        </NuxtLink>
      </h2>

      <p class="line-clamp-2 text-sm text-toned">
        {{ project.description || t('projects.noDescription') }}
      </p>

      <p class="text-xs text-muted">
        {{ t('projects.lastUpdated') }}: {{ formatDate(project.updatedAt) }}
      </p>

      <div class="mt-auto flex flex-wrap items-center gap-2 pt-2">
        <UButton
          v-if="canOpenEditor !== false && !project.deletedAt"
          :to="editorRoute(project)"
          class="relative z-10"
          color="neutral"
          variant="outline"
          size="xs"
          icon="i-lucide-workflow"
          :label="t('projects.openInEditor')"
        />
        <UButton
          v-if="!project.deletedAt"
          :to="`/projects/${project.id}/workflows`"
          class="relative z-10"
          color="primary"
          variant="soft"
          size="xs"
          icon="i-lucide-play-circle"
          :label="t('projects.workflows')"
        />
        <template v-if="project.canManage">
          <UButton
            v-if="!project.deletedAt"
            class="relative z-10"
            color="error"
            variant="ghost"
            size="xs"
            icon="i-lucide-trash-2"
            :label="t('projects.moveToTrash')"
            :loading="mutating"
            @click="emit('softDelete', project)"
          />
          <template v-else>
            <UButton
              class="relative z-10"
              color="primary"
              variant="ghost"
              size="xs"
              icon="i-lucide-rotate-ccw"
              :label="t('projects.restore')"
              :loading="mutating"
              @click="emit('restore', project)"
            />
            <UButton
              v-if="cms.isSuperAdmin.value"
              class="relative z-10"
              color="error"
              variant="ghost"
              size="xs"
              icon="i-lucide-trash-2"
              :label="t('projects.permanentDelete')"
              :loading="mutating"
              @click="emit('hardDelete', project)"
            />
          </template>
        </template>
      </div>
    </div>
  </UCard>
</template>
