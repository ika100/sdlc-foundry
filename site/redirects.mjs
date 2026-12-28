// Old slug -> new slug, both without base or slashes. astro.config.mjs turns each entry into an Astro redirect and
// check-dist.mjs keeps the old URL in dist/.
export const redirects = {
  'guides/autonomy-levels': 'compare',
  'scenarios/ship-a-system': 'guides/user-journey',
  'guides/domain-model': 'reference/domain-model',
  'guides/console': 'guides/notifications',
};
