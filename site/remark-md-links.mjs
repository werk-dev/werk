// Rewrites the relative .md links of docs/ to the site's routes at build time:
// x/y.md#a becomes /x/y/#a from the page's own folder, and index.md becomes its folder's route.
// Pages are read from the copy that copy-docs.mjs makes in src/content/docs/docs/, so every route starts with /docs/.
import { dirname, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const DOCS = fileURLToPath(new URL('src/content/docs/', import.meta.url));
const SCHEME = /^[a-z][a-z0-9+.-]*:/i;
const MD_LINK = /^([^#]*)\.md(#.*)?$/;

function route(url, page) {
	const match = MD_LINK.exec(url);
	if (!match || SCHEME.test(url) || url.startsWith('/')) return url;
	const target = relative(DOCS, resolve(dirname(page), match[1] + '.md'));
	if (target === '..' || target.startsWith('..' + sep)) return url;
	const slug = target.split(sep).join('/').slice(0, -'.md'.length).replace(/(^|\/)index$/, '').toLowerCase();
	return (slug ? '/' + slug + '/' : '/') + (match[2] || '');
}

function walk(node, page) {
	if (node.type === 'link') node.url = route(node.url, page);
	for (const child of node.children || []) walk(child, page);
}

export default function remarkMdLinks() {
	return (tree, file) => {
		const page = file.path || file.history[0];
		if (page) walk(tree, page);
	};
}
