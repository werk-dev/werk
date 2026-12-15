import { existsSync } from 'node:fs';
import { defineConfig, passthroughImageService } from 'astro/config';
import starlight from '@astrojs/starlight';
import remarkMdLinks from './remark-md-links.mjs';

const DOCS = new URL('../docs/', import.meta.url);

// The pages of docs/ sit under /docs/ on the site, so the home page owns /. docs/index.md has the slug 'docs'.
const SIDEBAR = [
	{ label: 'Start', items: [{ slug: 'docs', label: 'Overview' }, 'docs/first-five-minutes'] },
	{ label: 'Commands', items: [{ autogenerate: { directory: 'docs/commands' } }] },
	{ label: 'Skills', items: [{ autogenerate: { directory: 'docs/skills' } }] },
	{ label: 'Kits', items: [{ autogenerate: { directory: 'docs/kits' } }] },
	{ label: 'Rules', items: [{ autogenerate: { directory: 'docs/rules' } }] },
	{ label: 'Help', items: ['docs/troubleshooting', 'docs/changing-a-template-or-check', 'docs/removing-werk'] },
];

// Starlight refuses a sidebar slug with no page, so the sidebar keeps only what docs/ holds today.
const inDocs = (path) => (path === 'docs' ? 'index' : path.replace(/^docs\//, ''));
const onDisk = (item) => {
	if (item.autogenerate) return existsSync(new URL(inDocs(item.autogenerate.directory) + '/', DOCS));
	return existsSync(new URL(inDocs(item.slug || item) + '.md', DOCS));
};
const sidebar = SIDEBAR.map((group) => ({ ...group, items: group.items.filter(onDisk) })).filter(
	(group) => group.items.length > 0
);

export default defineConfig({
	site: 'https://getwerk.dev',
	image: { service: passthroughImageService() },
	markdown: { remarkPlugins: [remarkMdLinks] },
	integrations: [
		starlight({
			title: 'Werk',
			favicon: '/favicon.svg',
			customCss: ['./src/styles/theme.css', './src/styles/docs.css', './src/styles/code.css'],
			components: {
				Header: './src/components/overrides/Header.astro',
				SiteTitle: './src/components/overrides/SiteTitle.astro',
				Hero: './src/components/overrides/Hero.astro',
				PageTitle: './src/components/overrides/PageTitle.astro',
			},
			sidebar,
		}),
	],
});
