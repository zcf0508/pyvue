// Smoke-test the generated TextMate grammars against examples/todo_app.pvue.
//
// Run from the workspace root: pnpm test:grammar
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as path from 'node:path';
import { fileURLToPath } from 'node:url';

import onig from 'vscode-oniguruma';
import textmate from 'vscode-textmate';

const { loadWASM, OnigScanner, OnigString } = onig;
const { INITIAL, Registry } = textmate;
type IGrammar = any;

const packageRoot = path.resolve(
	path.dirname(fileURLToPath(import.meta.url)),
	'..',
);
const repoRoot = path.resolve(packageRoot, '../..');

function readJson(file: string): any {
	return JSON.parse(readFileSync(path.join(packageRoot, file), 'utf8'));
}

const wasm = readFileSync(
	path.join(
		packageRoot,
		'node_modules/vscode-oniguruma/release/onig.wasm',
	),
);
await loadWASM(wasm.buffer);

const grammars: Record<string, any> = {
	'source.pvue': readJson('syntaxes/pvue.tmLanguage.json'),
	'source.python.pvue': readJson(
		'syntaxes/python-pvue.tmLanguage.json',
	),
	// CSS is provided by VS Code in the editor; a stub keeps the smoke test
	// self-contained while still checking the style block is routed to it.
	'source.css': { scopeName: 'source.css', patterns: [] },
};

const registry = new Registry({
	onigLib: Promise.resolve({
		createOnigScanner: (patterns: string[]) => new OnigScanner(patterns),
		createOnigString: (source: string) => new OnigString(source),
	}),
	loadGrammar: async (scopeName: string) => grammars[scopeName] ?? null,
});

const grammar = await registry.loadGrammar('source.pvue');
assert.ok(grammar, 'source.pvue grammar should load');

interface Token {
	line: string;
	text: string;
	scopes: string[];
}

function tokenize(source: string, loaded: IGrammar): Token[] {
	const result: Token[] = [];
	let ruleStack = INITIAL;
	for (const line of source.split('\n')) {
		const lineTokens = loaded.tokenizeLine(line, ruleStack);
		for (const token of lineTokens.tokens) {
			result.push({
				line,
				text: line.slice(token.startIndex, token.endIndex),
				scopes: token.scopes,
			});
		}
		ruleStack = lineTokens.ruleStack;
	}
	return result;
}

function expectToken(
	tokens: Token[],
	text: string,
	scopePrefix: string,
	message: string,
): void {
	const found = tokens.some(
		(token) =>
			token.text.includes(text) &&
			token.scopes.some((scope) => scope.startsWith(scopePrefix)),
	);
	assert.ok(
		found,
		`${message}: expected ${JSON.stringify(text)} under ${scopePrefix}\n` +
			JSON.stringify(
				tokens.filter((token) => token.text.includes(text)).slice(0, 6),
				null,
				2,
			),
	);
}

const source = readFileSync(
	path.join(repoRoot, 'examples/todo_app.pvue'),
	'utf8',
);
const tokens = tokenize(source, grammar);

expectToken(tokens, 'dataclass', 'source.python.pvue', 'script block embeds Python');
expectToken(tokens, 'from', 'keyword', 'Python keywords are highlighted');
expectToken(tokens, 'Todo', 'source.python.pvue', 'Python class names');
expectToken(tokens, 'hbox', 'entity.name.tag', 'template tags');
expectToken(tokens, 'v-for', 'keyword.control', 'v-for directive');
expectToken(tokens, 'v-model', 'meta.attribute', 'v-model directive');
expectToken(tokens, 'state', 'expression.embedded.pvue', 'interpolation expression');
assert.ok(
	tokens.some(
		(token) =>
			token.text.includes('add_todo') &&
			token.scopes.includes('meta.attribute.directive.pvue') &&
			token.scopes.includes('source.python.pvue'),
	),
	'event handler expression should be embedded as Python',
);
expectToken(tokens, 'QLabel', 'source.css', 'style block embeds CSS');

console.log(`grammar smoke test passed (${tokens.length} tokens)`);
