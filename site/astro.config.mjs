import starlight from '@astrojs/starlight';
import { defineConfig } from 'astro/config';
import starlightLinksValidator from 'starlight-links-validator';
import { satteri } from '@astrojs/markdown-satteri';
import { satteriSampleNotes } from './src/plugins/remark-sample-notes.mjs';
import { satteriInlineDiagrams } from './src/plugins/rehype-inline-diagrams.mjs';

const description =
  'An agentic SDLC platform: Claude Code agents, slash commands and Copier templates that take a product from idea to Kubernetes via GitOps: secrets, Postgres, OpenTelemetry and Kyverno guard rails are one declaration each.';

export default defineConfig({
  site: 'https://ika100.github.io',
  base: '/sdlc-foundry',
  trailingSlash: 'always',
  // Astro 7 renders Markdown with Sätteri: the sample-marker plugin is an mdast plugin, the diagram inliner a hast plugin
  markdown: { processor: satteri({ mdastPlugins: [satteriSampleNotes], hastPlugins: [satteriInlineDiagrams] }) },
  integrations: [
    starlight({
      title: 'sdlc-foundry',
      description,
      logo: { src: './src/assets/logo.svg' },
      favicon: '/favicon.svg',
      social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/ika100/sdlc-foundry' }],
      // fonts are bundled with the site (no font CDN), like mermaid
      customCss: ['@fontsource-variable/inter', '@fontsource-variable/jetbrains-mono', './src/styles/custom.css'],
      expressiveCode: {
        themes: ['github-dark-default', 'github-light'],
        styleOverrides: {
          borderRadius: '0.75rem',
          codeFontFamily: 'var(--sl-font-mono)',
          uiFontFamily: 'var(--sl-font)',
          codeBackground: 'var(--code-bg)',
          codeForeground: 'var(--code-fg)',
        },
      },
      // pages written for the site link to their source; pages copied from docs/ set editUrl: false
      editLink: { baseUrl: 'https://github.com/ika100/sdlc-foundry/edit/main/site/' },
      // the header links the sibling site (Castline, which runs sdlc-foundry on a server) at top level
      components: { Footer: './src/components/Footer.astro', SocialIcons: './src/components/SocialIcons.astro' },
      lastUpdated: false,
      pagination: true,
      head: [
        { tag: 'meta', attrs: { name: 'theme-color', content: '#4f46e5' } },
        { tag: 'meta', attrs: { property: 'og:type', content: 'website' } },
        // proves ownership of the site to Google Search Console (sitemap submission, indexing reports)
        { tag: 'meta', attrs: { name: 'google-site-verification', content: 'xfKG4cPWIOR_O6czOJpAo9u-H4P9px8jXZFvmEoi_CQ' } },
        // the social preview picture (rendered from src/assets/og-image.svg by scripts/og-image.mjs)
        { tag: 'meta', attrs: { property: 'og:image', content: 'https://ika100.github.io/sdlc-foundry/og-image.png' } },
        { tag: 'meta', attrs: { property: 'og:image:width', content: '1200' } },
        { tag: 'meta', attrs: { property: 'og:image:height', content: '630' } },
        { tag: 'meta', attrs: { property: 'og:image:alt', content: 'sdlc-foundry: from a new repo to Kubernetes via GitOps, driven by Claude Code agents' } },
        { tag: 'meta', attrs: { name: 'twitter:image', content: 'https://ika100.github.io/sdlc-foundry/og-image.png' } },
        // structured data: search engines can show the project as software with its licence and source
        {
          tag: 'script',
          attrs: { type: 'application/ld+json' },
          content: JSON.stringify({
            '@context': 'https://schema.org',
            '@type': 'SoftwareSourceCode',
            name: 'sdlc-foundry',
            description,
            url: 'https://ika100.github.io/sdlc-foundry/',
            codeRepository: 'https://github.com/ika100/sdlc-foundry',
            license: 'https://www.apache.org/licenses/LICENSE-2.0',
            programmingLanguage: ['Python', 'TypeScript'],
            keywords: 'Claude Code, GitOps, Kubernetes, Argo CD, Copier, platform engineering, OpenTelemetry, Kyverno',
          }),
        },
        // a picture of the docs opens full size in a new tab (they fit the column instead of scrolling sideways)
        {
          tag: 'script',
          content:
            "document.addEventListener('click',e=>{const i=e.target.closest('.sl-markdown-content img[src*=\"/img/\"], .map img');"
            + "if(i&&!i.closest('a')){window.open(i.currentSrc||i.src,'_blank','noopener');}});",
        },
        { tag: 'meta', attrs: { name: 'keywords', content: 'claude code, gitops, kubernetes, argocd, copier, devbox, platform engineering, opentelemetry, kyverno' } },
      ],
      plugins: [starlightLinksValidator({ errorOnRelativeLinks: false, errorOnInvalidHashes: false })],
      sidebar: [
        {
          label: 'Why sdlc-foundry',
          items: [
            { label: 'Vision', slug: 'vision' },
            { label: 'The problem', slug: 'problem' },
            { label: 'Client value', slug: 'value' },
            { label: 'Compared with others', slug: 'compare' },
          ],
        },
        { label: 'Get started', items: [{ label: 'Quickstart', slug: 'get-started' }, { label: 'Run it on your laptop', slug: 'get-started/local-cluster' }, { label: 'Watch a real run', slug: 'get-started/watch-a-run' }] },
        {
          // in the order of the table on the scenarios page, so prev and next follow it
          label: 'Usage scenarios',
          items: [
            { label: 'All scenarios', slug: 'scenarios' },
            { label: 'Ship a system from zero', slug: 'scenarios/ship-a-system' },
            { label: 'Build a feature', slug: 'scenarios/build-a-feature' },
            { label: 'Promote to production safely', slug: 'scenarios/promote-safely' },
            { label: 'Add databases, caches, brokers and buckets', slug: 'scenarios/addons-secrets-observability' },
            { label: 'Back up and restore data', slug: 'scenarios/backup-and-restore' },
            { label: 'Run systems on your own cluster', slug: 'scenarios/own-clusters' },
            { label: 'Adopt an existing repository', slug: 'scenarios/adopt-existing' },
            { label: 'Harden for an audit', slug: 'scenarios/harden-for-audit' },
            { label: 'Worked example: project management app', slug: 'scenarios/project-management-app' },
            { label: 'Extend the platform', slug: 'scenarios/extend-the-platform' },
          ],
        },
        { label: 'Concepts', items: [{ autogenerate: { directory: 'concepts' } }] },
        {
          // listed by hand so the pages for maintainers sit in their own group; their URLs stay under guides/
          label: 'Guides',
          items: [
            { label: 'User journey', slug: 'guides/user-journey' },
            { label: 'How it works', slug: 'guides/how-it-works' },
            { label: 'Reviewing a spec', slug: 'guides/reviewing-a-spec' },
            { label: 'Spec documents', slug: 'guides/spec-documents' },
            { label: 'The local console', slug: 'guides/console' },
            { label: 'Autonomy per environment', slug: 'guides/autonomy' },
            { label: 'Autonomy levels', slug: 'guides/autonomy-levels' },
            { label: 'Merging on its own', slug: 'guides/auto-merge' },
            { label: 'Unattended delivery', slug: 'guides/unattended-delivery' },
            { label: 'Adopting and troubleshooting', slug: 'guides/adopting' },
            { label: 'The dispatcher', slug: 'guides/dispatch' },
            { label: 'Planning with a roadmap', slug: 'guides/roadmap' },
            { label: 'Upgrades', slug: 'guides/upgrades' },
            { label: 'Backup and restore', slug: 'guides/backup-and-restore' },
            { label: 'Shared clusters', slug: 'guides/clusters' },
            { label: 'Domain model in depth', slug: 'guides/domain-model' },
          ],
        },
        {
          label: 'Reference',
          items: [
            { label: 'Slash commands', slug: 'reference/commands' },
            { label: 'Shapes', slug: 'reference/shapes' },
            { label: 'Configuration', slug: 'reference/configuration' },
            { label: 'The cplat CLI', slug: 'reference/cplat' },
            { label: 'Public JSON outputs', slug: 'reference/json-outputs' },
            { label: 'Glossary', slug: 'reference/glossary' },
            { label: 'Changelog', slug: 'reference/changelog' },
          ],
        },
        {
          label: 'Community',
          items: [
            { label: 'Code of conduct', slug: 'community/code-of-conduct' },
            { label: 'Security policy', slug: 'community/security' },
            { label: 'Getting help', slug: 'community/support' },
            { label: 'Third-party notices', slug: 'community/third-party-notices' },
            { label: 'Impressum / Legal notice', slug: 'legal/imprint' },
            { label: 'Datenschutz / Privacy', slug: 'legal/privacy' },
          ],
        },
        {
          label: 'For maintainers',
          items: [
            { label: 'Contributing', slug: 'community/contributing' },
            { label: 'Writing the docs', slug: 'community/style-guide' },
            { label: 'Agent orchestration', slug: 'guides/agents' },
            { label: 'Adding a new shape', slug: 'guides/add-a-shape' },
            { label: 'Architecture', slug: 'guides/architecture' },
            { label: 'Performance measurements', slug: 'reference/performance' },
            { label: 'Measured baselines', slug: 'reference/baselines' },
            { label: 'Architecture decisions', collapsed: true, items: [{ autogenerate: { directory: 'reference/adr' } }] },
          ],
        },
      ],
    }),
  ],
});
