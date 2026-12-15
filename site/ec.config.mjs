import { defineEcConfig, ExpressiveCodeTheme } from '@astrojs/starlight/expressive-code';

// One theme for both modes: the blocks keep their own ground (see src/styles/code.css), and five syntax colours.
const theme = new ExpressiveCodeTheme({
	name: 'werk',
	type: 'dark',
	colors: { 'editor.background': '#1D1A3B', 'editor.foreground': '#EDEBFA' },
	settings: [
		{ scope: ['keyword', 'storage', 'keyword.control'], settings: { foreground: '#B7A8FF' } },
		{ scope: ['string', 'string.quoted'], settings: { foreground: '#FFD36B' } },
		{ scope: ['entity.name.function', 'support.function', 'variable.function'], settings: { foreground: '#7EE0B0' } },
		{ scope: ['constant.numeric', 'constant.language', 'support.constant'], settings: { foreground: '#FF9E7A' } },
		{ scope: ['comment', 'punctuation.definition.comment'], settings: { foreground: '#8F8AB8', fontStyle: 'italic' } },
	],
});

export default defineEcConfig({
	themes: [theme],
	useStarlightDarkModeSwitch: false,
	useStarlightUiThemeColors: false,
	styleOverrides: {
		borderRadius: '12px',
		borderWidth: '0px',
		codeFontFamily: 'var(--sl-font-mono)',
		codeFontSize: '0.906rem',
		codeLineHeight: '1.65',
		frames: { shadowColor: 'transparent', editorTabBarBackground: 'transparent' },
	},
});
