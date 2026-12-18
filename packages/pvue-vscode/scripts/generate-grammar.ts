// Generate TextMate grammars + VS Code language configuration from the Monogram
// grammar definitions in this package.
//
// Run from the workspace root: pnpm gen:grammar
import { mkdirSync, writeFileSync } from 'node:fs';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';

import { generateLanguageConfig } from 'monogram/language-configuration';
import { generateInjections, generateTmLanguage } from 'monogram/textmate';

import pvueGrammar from '../pvue.monogram.ts';
import pythonGrammar from '../python.monogram.ts';

const packageRoot = path.resolve(
	path.dirname(fileURLToPath(import.meta.url)),
	'..',
);

function writeJson(relativePath: string, value: unknown): void {
	const fullPath = path.join(packageRoot, relativePath);
	mkdirSync(path.dirname(fullPath), { recursive: true });
	writeFileSync(fullPath, JSON.stringify(value, null, 2) + '\n');
	console.log(`→ Generated ${relativePath}`);
}

writeJson('syntaxes/pvue.tmLanguage.json', generateTmLanguage(pvueGrammar));
for (const injection of generateInjections(pvueGrammar).files) {
	writeJson(
		`syntaxes/${injection.scopeName}.tmLanguage.json`,
		injection,
	);
}
writeJson(
	'syntaxes/python-pvue.tmLanguage.json',
	generateTmLanguage(pythonGrammar),
);
writeJson(
	'languages/pvue-language-configuration.json',
	generateLanguageConfig(pvueGrammar),
);
