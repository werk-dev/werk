import { defineCollection } from 'astro:content';
import { docsLoader } from '@astrojs/starlight/loaders';
import { docsSchema } from '@astrojs/starlight/schema';

// The pages live in docs/ at the repository root; copy-docs.mjs copies them here before each build.
export const collections = {
	docs: defineCollection({ loader: docsLoader(), schema: docsSchema() }),
};
