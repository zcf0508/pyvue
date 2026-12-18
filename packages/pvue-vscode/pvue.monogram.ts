// .pvue single-file component grammar for Monogram.
//
// A .pvue file is a set of top-level blocks (<script setup>, <template>, <style>):
// - <template> is markup (HTML-like Qt widget tags) with Vue-style directives
//   (v-if/v-else-if/v-else/v-for/v-model, :prop, @event) and {{ python expressions }};
// - <script setup> embeds the bundled Python grammar (source.python.pvue);
// - <style> embeds CSS (source.css).
//
// The template attribute rules are adapted from Monogram's Vue template fixture
// (test/fixtures/vuetpl.ts, MIT) and its single-file component fixture (vuesfc.ts).

import {
	adjacent,
	alt,
	altPattern,
	anyChar,
	defineGrammar,
	type EmbedDecl,
	many,
	noneOf,
	opt,
	oneOf,
	plus,
	range,
	rule,
	seq,
	star,
	token,
} from 'monogram/api';
import {
	elements as htmlElements,
	markup as htmlMarkup,
	markupRules,
	tokens as H,
} from 'monogram/grammars/html';

const word = oneOf(range('A', 'Z'), range('a', 'z'), range('0', '9'), '_');
const space = oneOf('\t', '\n', '\f', '\r', ' ');
const { Name, VoidName, AttrValue, UnquotedValue, Text, RawText, Comment, Doctype } = H;

const DirName = token(seq('v-', plus(noneOf(space, '/', '>', '=', '<', ':', '.'))));
const Part = token(seq(oneOf(range('a', 'z'), range('A', 'Z'), '_'), star(oneOf(word, '-'))));
const DynArg = token(seq('[', star(noneOf(']', space, '/', '>', '=', '<')), ']'));
const BracketName = token(seq('[', star(noneOf(space, '/', '>', '=', '<', '.'))));
const Generic = token(
	seq(
		noneOf(space, '/', '>', '=', '<', range('a', 'z'), range('A', 'Z'), '_', ':', '.', '@', '#', '['),
		star(noneOf(space, '/', '>', '=', '<', '.', '[')),
	),
);
const Modifier = token(plus(noneOf(space, '/', '>', '=', '<', '.')));
const AttrName = token(plus(noneOf(space, '/', '>', '=', '<', '\0')), {
	scope: 'entity.other.attribute-name',
});
const Interpolation = token(seq('{{', star(anyChar(), { greedy: false }), '}}'), {
	scope: 'expression.embedded.pvue',
});
const BlockText = token(plus(noneOf('<')), { scope: 'source.embedded' });

const Value = rule(() => [['=', alt(AttrValue, UnquotedValue)]]);
const DynamicArg = rule(() => [
	[DynArg, many(adjacent, alt(Part, DirName, Generic, DynArg, ':', '@', '#'))],
]);
const Arg = rule(() => [
	DynamicArg,
	[
		alt(Part, DirName, Generic, ':', '@', '#'),
		many(adjacent, alt(Part, DirName, Generic, DynArg, ':', '@', '#')),
	],
]);
const Shorthand = rule(() => [':', '@', '.']);
const SlotRest = rule(() => [['.', many(adjacent, alt('.', Modifier))]]);
const DirHead = rule(() => [
	[alt('v-if', 'v-else-if', 'v-else', 'v-for'), opt(adjacent, ':', opt(adjacent, Arg))],
	['v-slot', opt(adjacent, ':', opt(adjacent, Arg)), opt(adjacent, SlotRest)],
	[DirName, opt(adjacent, ':', opt(adjacent, Arg))],
	[Shorthand, opt(adjacent, Arg)],
	['#', opt(adjacent, Arg), opt(adjacent, SlotRest)],
]);
const Modifiers = () => opt(adjacent, '.', many(adjacent, alt('.', Modifier)));
const Control = rule(
	() => [
		[
			alt('v-if', 'v-else-if', 'v-else', 'v-for'),
			opt(adjacent, ':', opt(adjacent, Arg)),
			Modifiers(),
			opt(Value),
		],
	],
	{ scope: 'meta.attribute.directive.control.pvue' },
);
const Directive = rule(
	() => [[DirHead, Modifiers(), opt(Value)]],
	{ scope: 'meta.attribute.directive.pvue' },
);
const Attr = rule(() => [
	Control,
	Directive,
	[
		Part,
		many(adjacent, alt(Part, DirName, Generic, DynArg, BracketName, Modifier, ':', '.', '@', '#')),
		opt(Value),
	],
	[
		alt(Generic, DynArg),
		many(adjacent, alt(Part, DirName, Generic, DynArg, BracketName, Modifier, ':', '.', '@', '#')),
		opt(Value),
	],
]);

const { Element, Node, Document } = markupRules({
	TagName: Name,
	Attr,
	text: [Interpolation, Doctype],
	rawText: [RawText, BlockText],
});

export const tokens = {
	DirName,
	Part,
	Name,
	VoidName,
	DynArg,
	BracketName,
	Generic,
	Modifier,
	Interpolation,
	AttrName,
	AttrValue,
	UnquotedValue,
	Text,
	RawText,
	BlockText,
	Comment,
	Doctype,
};
export const rules = {
	Value,
	DynamicArg,
	Arg,
	Shorthand,
	SlotRest,
	DirHead,
	Control,
	Directive,
	Attr,
	Node,
	Element,
	Document,
};

const templateElements: any = {
	...htmlElements,
	tagTokens: [
		{ token: 'AttrValue', after: '=' },
		{ token: 'UnquotedValue', after: '=' },
		{ token: 'Modifier', after: '.', inner: true },
	],
	textTokens: [...(htmlElements.textTokens ?? []), { token: 'Interpolation' }],
	voidTags: { ...htmlElements.voidTags!, ignoreCase: false },
	rawText: [{ tags: ['script', 'style'], token: 'RawText' }],
};

const elements: any = {
	...templateElements,
	root: {
		rawText: [
			{
				tags: ['template'],
				token: 'BlockText',
				unlessAttribute: { name: 'lang', values: [null, '', 'html'] },
			},
			{ tags: '*', token: 'BlockText' },
		],
	},
};

const { optionalEndTags: _optionalEndTags, ...markupFacts } = htmlMarkup as any;
const markup: any = { ...markupFacts, language: 'html.pvue' };

const py = {
	language: 'source.python.pvue',
	include: 'source.python.pvue',
};

const embeds: EmbedDecl[] = [
	{ token: BlockText, tag: ['template'], language: 'text.html.derivative' },
	{
		token: BlockText,
		tag: ['script'],
		language: 'source.python.pvue',
		lang: { py: 'source.python.pvue', python: 'source.python.pvue' },
		forceClose: true,
	},
	{ token: BlockText, tag: ['style'], language: 'source.css' },
	{ token: BlockText, tag: '*', language: 'text' },
	{ token: AttrValue, within: Directive, ...py },
	{ token: UnquotedValue, within: Directive, ...py },
	{ token: DynArg, within: DynamicArg, ...py },
	{ token: Interpolation, ...py },
];

const name = 'entity.other.attribute-name';
const sep = 'punctuation.separator.key-value';
const scopes: Record<string, string[]> = {
	'punctuation.definition.tag': ['<', '>', '/'],
	'keyword.control.loop': ['v-for'],
	'keyword.control.conditional': ['v-if', 'v-else-if', 'v-else'],
	'punctuation.definition.interpolation.begin': ['{{'],
	'punctuation.definition.interpolation.end': ['}}'],
	[sep]: ['[', ']'],
};

const contextualScopes = [
	{ literal: ':', within: Shorthand, scope: 'punctuation.attribute-shorthand.bind' },
	{ literal: '.', within: Shorthand, scope: 'punctuation.attribute-shorthand.bind' },
	{ literal: '@', within: Shorthand, scope: 'punctuation.attribute-shorthand.event' },
	{ literal: '#', within: DirHead, scope: 'punctuation.attribute-shorthand.slot' },
	{ literal: ':', within: [DirHead, Arg, DynamicArg], scope: sep },
	{ literal: '.', within: Directive, scope: sep },
	{ token: DirName, within: [DirHead, Arg, DynamicArg], scope: name },
	{ token: Part, within: [Arg, DynamicArg], scope: name },
	{ token: Modifier, within: Directive, scope: name },
];

export default defineGrammar({
	name: 'pvue',
	displayName: 'PyVue SFC',
	scopeName: 'source.pvue',
	tokens,
	rules,
	entry: Document,
	scopes,
	contextualScopes,
	embeds,
	elements,
	markup,
});
