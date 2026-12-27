<script setup lang="ts">
import type { ComarkTree } from 'comark'
import { ComarkRenderer } from '@comark/vue'
import { parse } from 'comark'
import homeDeMarkdown from '~/content/pages/home.de.md?raw'
import homeEnMarkdown from '~/content/pages/home.en.md?raw'

interface LandingFact {
  label: string
  value: string
}

interface LandingLink {
  label: string
  to: string
}

interface LandingCard {
  title: string
  description: string
  icon?: string
  badge?: string
  linkLabel?: string
  to?: string
}

interface LandingSection {
  anchor?: string
  headline?: string
  title: string
  description?: string
  display?: 'grid' | 'rows'
  cards?: LandingCard[]
}

interface LandingFrontmatter {
  title: string
  hero: {
    headline?: string
    title: string
    description?: string
    badges?: string[]
    facts?: LandingFact[]
    primaryLink?: LandingLink
  }
  sections?: LandingSection[]
  entryPoints?: {
    anchor?: string
    headline?: string
    title: string
    description?: string
    coreCards?: LandingCard[]
  }
  statusSection?: {
    anchor?: string
    headline?: string
    title: string
  }
}

interface ParsedLandingPage {
  frontmatter: LandingFrontmatter
  tree: ComarkTree
}

const { locale, t } = useI18n()
const cmsEnabled = useCmsEnabled()
const cms = useCms()

const markdownByLocale: Record<string, string> = {
  en: homeEnMarkdown,
  de: homeDeMarkdown,
}

const { data: landingPage } = await useAsyncData<ParsedLandingPage>(
  'landing-page-markdown',
  async () => {
    const source = markdownByLocale[locale.value] ?? homeEnMarkdown
    const tree = await parse(source)
    return {
      frontmatter: tree.frontmatter as LandingFrontmatter,
      tree,
    }
  },
  {
    watch: [locale],
  },
)

const heroLinks = computed(() => {
  const links: Array<{
    label: string
    to: string
    icon: string
    color?: 'primary' | 'neutral'
    variant?: 'solid' | 'subtle'
  }> = []

  const primary = landingPage.value?.frontmatter.hero.primaryLink
  if (primary?.label && primary.to) {
    links.push({
      label: primary.label,
      to: primary.to,
      icon: 'i-lucide-arrow-right',
    })
  }

  if (cmsEnabled) {
    links.push({
      label: t('nav.projects'),
      to: '/projects',
      color: 'neutral',
      variant: 'subtle',
      icon: 'i-lucide-arrow-right',
    })
  }

  return links
})

const entryPointCards = computed<LandingCard[]>(() => {
  const coreCards = landingPage.value?.frontmatter.entryPoints?.coreCards ?? []
  if (!cmsEnabled)
    return coreCards

  const cmsCards: LandingCard[] = [
    {
      title: t('nav.projects'),
      description: t('cms.landing.projectsDescription'),
      icon: 'i-lucide-folder-kanban',
      linkLabel: t('cms.landing.openProjects'),
      to: '/projects',
    },
    {
      title: t('nav.groups'),
      description: t('cms.landing.groupsDescription'),
      icon: 'i-lucide-users',
      linkLabel: t('cms.landing.openGroups'),
      to: '/groups',
    },
  ]

  if (!cms.user.value) {
    cmsCards.push({
      title: t('nav.login'),
      description: t('cms.landing.loginDescription'),
      icon: 'i-lucide-key-round',
      linkLabel: t('cms.landing.openLogin'),
      to: '/login',
    })
  }

  return [...cmsCards, ...coreCards]
})

function resolveCardIcon(card: LandingCard): string {
  return card.icon || 'i-lucide-layout-panel-top'
}
</script>

<template>
  <UPage v-if="landingPage">
    <UPageHero
      :headline="landingPage.frontmatter.hero.headline ?? landingPage.frontmatter.title"
      :title="landingPage.frontmatter.hero.title"
      :description="landingPage.frontmatter.hero.description"
      orientation="vertical"
      :links="heroLinks"
    >
      <div class="space-y-4">
        <div
          v-if="landingPage.frontmatter.hero.badges?.length"
          class="flex flex-wrap gap-2"
        >
          <UBadge
            v-for="badge in landingPage.frontmatter.hero.badges"
            :key="badge"
            color="neutral"
            variant="subtle"
          >
            {{ badge }}
          </UBadge>
        </div>

        <UCard class="bg-elevated">
          <div class="space-y-4">
            <div
              v-for="fact in landingPage.frontmatter.hero.facts ?? []"
              :key="fact.label"
              class="rounded-lg border border-default bg-default px-4 py-3"
            >
              <p class="text-xs font-semibold uppercase tracking-widest text-muted">
                {{ fact.label }}
              </p>
              <p class="mt-2 text-sm text-toned">
                {{ fact.value }}
              </p>
            </div>
          </div>
        </UCard>
      </div>
    </UPageHero>

    <UPageSection
      v-for="section in landingPage.frontmatter.sections ?? []"
      :id="section.anchor || undefined"
      :key="section.anchor ?? section.title"
      :headline="section.headline || undefined"
      :title="section.title"
      :description="section.description || undefined"
    >
      <UPageGrid v-if="section.display === 'grid'" class="lg:grid-cols-2">
        <UCard
          v-for="card in section.cards ?? []"
          :key="card.title"
          class="h-full"
        >
          <div class="flex h-full flex-col gap-4">
            <div class="flex items-start gap-3">
              <UIcon :name="resolveCardIcon(card)" class="mt-1 size-5 shrink-0 text-primary" />
              <div class="space-y-3">
                <UBadge v-if="card.badge" color="neutral" variant="soft">
                  {{ card.badge }}
                </UBadge>
                <div>
                  <h3 class="text-base font-semibold text-highlighted">
                    {{ card.title }}
                  </h3>
                  <p class="mt-2 text-sm text-toned">
                    {{ card.description }}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </UCard>
      </UPageGrid>

      <div v-else class="space-y-4">
        <UCard
          v-for="card in section.cards ?? []"
          :key="card.title"
        >
          <div class="flex items-start gap-3">
            <UIcon :name="resolveCardIcon(card)" class="mt-1 size-5 shrink-0 text-primary" />
            <div class="space-y-2">
              <UBadge v-if="card.badge" color="neutral" variant="soft">
                {{ card.badge }}
              </UBadge>
              <div>
                <h3 class="text-base font-semibold text-highlighted">
                  {{ card.title }}
                </h3>
                <p class="mt-2 text-sm text-toned">
                  {{ card.description }}
                </p>
              </div>
            </div>
          </div>
        </UCard>
      </div>
    </UPageSection>

    <UPageSection
      v-if="landingPage.frontmatter.entryPoints && entryPointCards.length"
      :id="landingPage.frontmatter.entryPoints.anchor || undefined"
      :headline="landingPage.frontmatter.entryPoints.headline || undefined"
      :title="landingPage.frontmatter.entryPoints.title"
      :description="landingPage.frontmatter.entryPoints.description || undefined"
    >
      <UPageGrid class="lg:grid-cols-2">
        <UCard
          v-for="card in entryPointCards"
          :key="`${card.to ?? ''}-${card.title}`"
          class="h-full"
        >
          <div class="flex h-full flex-col gap-4">
            <div class="flex items-start gap-3">
              <UIcon :name="resolveCardIcon(card)" class="mt-1 size-5 shrink-0 text-primary" />
              <div class="space-y-3">
                <UBadge v-if="card.badge" color="neutral" variant="soft">
                  {{ card.badge }}
                </UBadge>
                <div>
                  <h3 class="text-base font-semibold text-highlighted">
                    {{ card.title }}
                  </h3>
                  <p class="mt-2 text-sm text-toned">
                    {{ card.description }}
                  </p>
                </div>
              </div>
            </div>

            <div v-if="card.linkLabel && card.to" class="mt-auto">
              <UButton
                :to="card.to"
                color="neutral"
                variant="subtle"
                trailing-icon="i-lucide-arrow-right"
              >
                {{ card.linkLabel }}
              </UButton>
            </div>
          </div>
        </UCard>
      </UPageGrid>
    </UPageSection>

    <UPageSection
      v-if="landingPage.frontmatter.statusSection"
      :id="landingPage.frontmatter.statusSection.anchor || undefined"
      :headline="landingPage.frontmatter.statusSection.headline || undefined"
      :title="landingPage.frontmatter.statusSection.title"
    >
      <UCard>
        <div class="flex items-start gap-3">
          <UIcon name="i-lucide-info" class="mt-1 size-5 shrink-0 text-primary" />
          <div class="prose prose-sm max-w-none text-toned">
            <ComarkRenderer :tree="landingPage.tree" />
          </div>
        </div>
      </UCard>
    </UPageSection>
  </UPage>
</template>
