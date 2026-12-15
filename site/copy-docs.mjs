// Copies every .md page of docs/ into src/content/docs/docs/ before each build, keeping folders, so Starlight's
// own docsLoader() reads them and the pages sit under /docs/, which leaves / to the home page.
// docs/ stays the one source; the copy is git-ignored.
import { copyFileSync, lstatSync, mkdirSync, readdirSync, rmSync } from 'node:fs';
import { dirname, join, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const FROM = fileURLToPath(new URL('../docs', import.meta.url));
const ROOT = fileURLToPath(new URL('src/content/docs', import.meta.url));
const TO = join(ROOT, 'docs');

function refuseLink(path, shown) {
	if (lstatSync(path).isSymbolicLink()) {
		console.error('docs/' + shown + ' is a link; the site copies no link');
		process.exit(1);
	}
}

function pages(rel) {
	return readdirSync(join(FROM, rel), { withFileTypes: true }).flatMap((entry) => {
		const path = join(rel, entry.name);
		refuseLink(join(FROM, path), path.split(sep).join('/'));
		if (entry.isDirectory()) return pages(path);
		return entry.name.endsWith('.md') ? [path] : [];
	});
}

refuseLink(FROM, '');
const found = pages('');
rmSync(ROOT, { recursive: true, force: true });
for (const page of found) {
	mkdirSync(dirname(join(TO, page)), { recursive: true });
	copyFileSync(join(FROM, page), join(TO, page));
}
console.log(found.length + ' pages copied');
