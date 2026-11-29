"""Design system for the Agentic AI workspace — rebuilt from tokens up.

One place owns colour, type, spacing, elevation and motion.  Panels compose
semantic classes; they never invent palette values.  The language is dark-first
with a full light theme, layered surfaces, restrained accent, and motion that
respects ``prefers-reduced-motion``.
"""

from __future__ import annotations


def _code_highlight_css() -> str:
    """Pygments styles for fenced code blocks (light and dark variants)."""
    try:
        from pygments.formatters import HtmlFormatter
    except ImportError:  # pragma: no cover - pygments ships with nicegui
        return ""
    return (
        HtmlFormatter(nobackground=True).get_style_defs(".codehilite")
        + HtmlFormatter(nobackground=True, style="github-dark").get_style_defs(
            ".body--dark .codehilite"
        )
    )


APP_CSS = r"""
/* ==========================================================================
   1 · Design tokens
   ========================================================================== */
:root {
  color-scheme: dark;

  /* surfaces — a quiet ladder: canvas, raised cards, then hover */
  --bg: #0a0e14;
  --bg-elevated: #0f141d;
  --surface: #0f141d;
  --surface-2: #131a26;
  --surface-3: #182031;
  --surface-hover: #141b28;
  --surface-glass: rgba(15, 20, 29, 0.92);

  /* lines — quiet neutral, no indigo cast on large surfaces */
  --line: rgba(148, 163, 184, 0.14);
  --line-strong: rgba(148, 163, 184, 0.24);
  --line-accent: rgba(148, 163, 184, 0.24);

  /* type */
  --text: #eef1f8;
  --text-soft: #c5cde0;
  --text-muted: #8b95ab;
  --text-faint: #78839a;

  /* accent — indigo primary, teal secondary */
  --accent: #818cf8;
  --accent-strong: #6366f1;
  --accent-deep: #4f46e5;
  --accent-deeper: #4338ca;
  --accent-soft: rgba(129, 140, 248, 0.14);
  --accent-ring: rgba(129, 140, 248, 0.45);

  --teal: #2dd4bf;
  --teal-soft: rgba(45, 212, 191, 0.12);
  --amber: #fbbf24;
  --amber-soft: rgba(251, 191, 36, 0.12);
  --rose: #fb7185;
  --rose-soft: rgba(251, 113, 133, 0.12);
  --cyan: #22d3ee;
  --cyan-soft: rgba(34, 211, 238, 0.12);
  --green: #34d399;
  --green-soft: rgba(52, 211, 153, 0.12);

  /* controls */
  --input-bg: #0f141d;
  --input-border: rgba(148, 163, 184, 0.16);

  /* geometry — one radius scale */
  --r-xs: 6px;
  --r-sm: 10px;
  --r-md: 14px;
  --r-lg: 18px;
  --r-xl: 24px;
  --r-pill: 999px;

  /* spacing scale (4px base) */
  --s-1: 4px;
  --s-2: 8px;
  --s-3: 12px;
  --s-4: 16px;
  --s-5: 20px;
  --s-6: 24px;
  --s-8: 32px;
  --s-10: 40px;
  --s-12: 48px;

  /* elevation */
  --shadow-1: 0 1px 2px rgba(0, 0, 0, 0.25);
  --shadow-2: 0 8px 24px rgba(0, 0, 0, 0.28);
  --shadow-3: 0 24px 64px rgba(0, 0, 0, 0.4);
  --glow-accent: 0 0 0 1px var(--accent-ring), 0 8px 28px rgba(99, 102, 241, 0.18);

  /* layout */
  --sidebar-w: 248px;
  --topbar-h: 64px;
  --content-max: 1120px;

  /* type */
  --font: "Inter", "Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system,
    BlinkMacSystemFont, sans-serif;
  --font-mono: "JetBrains Mono", "Cascadia Code", "SF Mono", ui-monospace, Menlo, Consolas, monospace;

  /* motion */
  --ease: cubic-bezier(0.22, 1, 0.36, 1);
  --t-fast: 140ms var(--ease);
  --t-med: 220ms var(--ease);
  --t-slow: 360ms var(--ease);

  /* Quasar palette — force components onto the same base, never pure black */
  --q-primary: #4f46e5;
  --q-secondary: #2dd4bf;
  --q-accent: #818cf8;
  --q-positive: #34d399;
  --q-negative: #fb7185;
  --q-info: #22d3ee;
  --q-warning: #fbbf24;
  --q-dark: #0a0e14;
  --q-dark-page: #0a0e14;
}

/* Rebind Quasar dark vars on the body so nothing falls back to #121212 */
body.body--dark {
  --q-dark: #0a0e14;
  --q-dark-page: #0a0e14;
  --q-dark-page: #0a0e14;
}

body:not(.body--dark) {
  color-scheme: light;

  --bg: #f4f5f9;
  --bg-elevated: #ffffff;
  --surface: #ffffff;
  --surface-2: #f7f8fc;
  --surface-3: #eef1f7;
  --surface-hover: #e9edf5;
  --surface-glass: rgba(255, 255, 255, 0.82);

  --line: #e3e7f0;
  --line-strong: #cfd6e4;
  --line-accent: rgba(99, 102, 241, 0.3);

  --text: #12151d;
  --text-soft: #2e3545;
  --text-muted: #5d677c;
  --text-faint: #656e82;

  --accent: #4f46e5;
  --accent-strong: #4f46e5;
  --accent-deep: #4f46e5;
  --accent-deeper: #4338ca;
  --accent-soft: rgba(99, 102, 241, 0.1);
  --accent-ring: rgba(99, 102, 241, 0.35);

  --teal: #0d9488;
  --teal-soft: rgba(13, 148, 136, 0.1);
  --amber: #b45309;
  --amber-soft: rgba(180, 83, 9, 0.1);
  --rose: #e11d48;
  --rose-soft: rgba(225, 29, 72, 0.09);
  --cyan: #0891b2;
  --cyan-soft: rgba(8, 145, 178, 0.1);
  --green: #059669;
  --green-soft: rgba(5, 150, 105, 0.1);

  --input-bg: #f6f7fb;
  --input-border: #d7dde9;

  --shadow-1: 0 1px 2px rgba(18, 21, 29, 0.05);
  --shadow-2: 0 8px 24px rgba(18, 21, 29, 0.07);
  --shadow-3: 0 24px 56px rgba(18, 21, 29, 0.1);
  --glow-accent: 0 0 0 1px var(--accent-ring), 0 8px 24px rgba(99, 102, 241, 0.14);

  --q-primary: #4f46e5;
  --q-secondary: #0d9488;
  --q-dark: #ffffff;
  --q-dark-page: #f4f5f9;
}

/* legacy aliases — resolve on body so light/dark both inherit correctly */
body {
  --app-bg: var(--bg);
  --app-bg-soft: var(--bg-elevated);
  --app-surface: var(--surface);
  --app-surface-2: var(--surface-2);
  --app-surface-3: var(--surface-3);
  --app-surface-hover: var(--surface-hover);
  --app-border: var(--line);
  --app-border-strong: var(--line-strong);
  --app-text: var(--text);
  --app-text-soft: var(--text-soft);
  --app-muted: var(--text-muted);
  --app-dim: var(--text-faint);
  --app-accent: var(--accent);
  --app-accent-soft: var(--accent-soft);
  --app-input: var(--input-bg);
  --app-radius: var(--r-md);
  --app-radius-sm: var(--r-sm);
  --app-font: var(--font);
}

/* ==========================================================================
   2 · Base
   ========================================================================== */
html,
body {
  height: 100%;
}

body {
  margin: 0;
  overflow: hidden;
  color: var(--text);
  background: var(--bg);
  font-family: var(--font);
  font-size: 14px;
  line-height: 1.5;
  font-synthesis-weight: none;
  text-rendering: optimizeLegibility;
  -webkit-font-smoothing: antialiased;
}

/* Flat base — canvas uses --bg so light mode paints light */
html {
  background: var(--bg);
}

html,
body {
  background: var(--bg);
  color: var(--text);
}

/* Dark surfaces — canvas stays flat, panels and cards sit one step above */
body.body--dark .q-layout,
body.body--dark .q-page-container,
body.body--dark .q-page,
body.body--dark .nicegui-content,
body.body--dark .app-root,
body.body--dark .app-main,
body.body--dark .app-scroll,
body.body--dark .page-wrap,
body.body--dark .app-tab-panels {
  background: var(--bg) !important;
  color: var(--text);
}

body.body--dark .app-sidebar {
  background: var(--bg-elevated) !important;
  color: var(--text);
}

/* Light surfaces — honour --bg (light palette) */
body:not(.body--dark) .q-layout,
body:not(.body--dark) .q-page-container,
body:not(.body--dark) .q-page,
body:not(.body--dark) .nicegui-content,
body:not(.body--dark) .app-root,
body:not(.body--dark) .app-main,
body:not(.body--dark) .app-scroll,
body:not(.body--dark) .page-wrap {
  background: var(--bg) !important;
  color: var(--text);
}

body:not(.body--dark) .app-sidebar {
  background: var(--bg-elevated) !important;
  color: var(--text);
}

body.body--dark .q-layout,
body.body--dark .q-page-container,
body.body--dark .q-page,
body.body--dark .nicegui-content,
body.body--dark .app-root,
body.body--dark .app-main,
body.body--dark .app-scroll {
  color: var(--text) !important;
}

* {
  box-sizing: border-box;
}

::selection {
  color: var(--text);
  background: var(--accent-soft);
}

button,
input,
textarea,
select {
  font: inherit;
  color: inherit;
}

:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
  border-radius: var(--r-xs);
}

.nicegui-content {
  padding: 0 !important;
}

.q-page {
  min-height: 0;
}

/* Quasar overrides — keep inputs and selects inside our language */
.q-field__control {
  color: var(--text) !important;
}

.q-field__label {
  color: var(--text-muted) !important;
}

.q-radio__label {
  color: var(--text-soft) !important;
}

.q-item__label {
  color: var(--text) !important;
}

.q-menu,
.q-dialog__card,
.q-card {
  background: var(--surface) !important;
  color: var(--text) !important;
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  box-shadow: var(--shadow-3);
}

/* Dark-mode Quasar defaults are pure black / high-contrast white borders.
   Force every elevated piece onto the #0a0e14 surface scale. */
body.body--dark .q-card,
body.body--dark .q-dialog__card,
body.body--dark .q-menu,
body.body--dark .q-drawer,
body.body--dark .q-header,
body.body--dark .q-footer,
body.body--dark .q-page-container {
  background: var(--surface) !important;
  color: var(--text) !important;
}

body.body--dark .q-drawer,
body.body--dark .q-header,
body.body--dark .q-footer {
  background: var(--surface) !important;
  border-color: var(--line) !important;
}

body.body--dark .q-table__card,
body.body--dark .q-table--dark,
body.body--dark .q-table__card--dark,
body.body--dark .q-table {
  background: var(--surface) !important;
  color: var(--text) !important;
}

body.body--dark .q-table--dark thead,
body.body--dark .q-table--dark tr,
body.body--dark .q-table--dark th,
body.body--dark .q-table--dark td,
body.body--dark .q-table--dark .q-table__bottom,
body.body--dark .q-table th,
body.body--dark .q-table td {
  border-color: var(--line) !important;
  background: transparent !important;
}

body.body--dark .q-table--dark thead {
  background: var(--surface) !important;
}

body.body--dark .q-field--outlined .q-field__control:before {
  border-color: var(--input-border) !important;
}

body.body--dark .q-field__control {
  background: transparent;
}

body.body--dark .q-field--filled .q-field__control,
body.body--dark .q-input .q-field__control {
  background: var(--surface) !important;
}

body.body--dark .q-uploader {
  background: transparent !important;
  border-color: var(--line-strong) !important;
}

body.body--dark .q-uploader__header {
  background: var(--surface) !important;
}

body.body--dark .q-item,
body.body--dark .q-select__menu {
  background: var(--surface);
  color: var(--text);
}

body.body--dark .q-toggle__label,
body.body--dark .q-radio__label,
body.body--dark .q-item__label,
body.body--dark .q-field__label {
  color: var(--text-soft) !important;
}

body.body--dark .q-table {
  background: transparent;
  color: var(--text);
}

.q-table th {
  color: var(--text-muted) !important;
  font-weight: 600;
  font-size: 11px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.q-table td {
  color: var(--text-soft) !important;
  border-color: var(--line) !important;
}

.q-table__middle th:first-child,
.q-table__middle td:first-child {
  padding-left: 14px;
}

.q-toggle__label {
  color: var(--text-soft) !important;
}

.q-linear-progress {
  background: var(--surface);
  border-radius: var(--r-pill);
  overflow: hidden;
}

.q-linear-progress__model {
  background: linear-gradient(90deg, var(--accent-strong), var(--teal));
}

.q-uploader {
  background: transparent !important;
  border: 1px dashed var(--line-strong) !important;
  border-radius: var(--r-md) !important;
  overflow: hidden;
}

.q-uploader__header {
  background: transparent !important;
  color: var(--text-muted) !important;
  border-bottom: 1px solid var(--line);
  min-height: 48px;
}

.q-uploader__list {
  padding: 8px 12px !important;
  color: var(--text-soft) !important;
}

.q-tooltip {
  background: var(--surface) !important;
  color: var(--text) !important;
  border: 1px solid var(--line);
  border-radius: var(--r-xs);
  font-size: 11.5px;
  box-shadow: var(--shadow-2);
}

.q-notification {
  border-radius: var(--r-md) !important;
  border: 1px solid var(--line);
  box-shadow: var(--shadow-2);
  background: var(--surface) !important;
  color: var(--text) !important;
}

/* ==========================================================================
   3 · Shell — sidebar · topbar · main
   ========================================================================== */
.app-root {
  display: grid;
  grid-template-columns: var(--sidebar-w) minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  width: 100%;
  align-self: stretch;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
}

.app-root.sidebar-collapsed {
  grid-template-columns: 0 minmax(0, 1fr);
}

.app-root.sidebar-collapsed .app-sidebar {
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  transform: translateX(-12px);
}

/* On the chat panel the chrome is minimal and the sidebar is hidden through
   ``.sidebar-collapsed`` — the grid keeps its two columns so the workspace
   never collapses into an implicit row. */
.app-root.panel-chat {
  --topbar-h: 44px;
}

/* ---------------------------------------------------------------- sidebar */
.app-sidebar {
  position: relative;
  z-index: 30;
  border-right: 1px solid var(--line);
  background: var(--surface);
  transition: opacity var(--t-med), transform var(--t-med);
  min-width: 0;
}

.sidebar-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: var(--s-4) var(--s-3);
  gap: var(--s-3);
}

/* Mobile drawer backdrop — a real element so tapping outside can close it. */
.mobile-scrim {
  display: none;
}

.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 6px 8px 10px;
}

.brand-mark {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  color: var(--text);
  background: transparent;
  border: 1px solid var(--line);
  box-shadow: none;
  flex: 0 0 auto;
}

.brand-mark .q-icon {
  font-size: 20px;
}

.brand-copy {
  min-width: 0;
}

.brand-title {
  font-size: 14.5px;
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.15;
}

.brand-kicker {
  font-size: 11px;
  color: var(--text-faint);
  margin-top: 2px;
  letter-spacing: 0.02em;
}

.workspace-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: var(--surface);
  min-width: 0;
}

.workspace-copy {
  flex: 1;
  min-width: 0;
}

.workspace-glyph {
  width: 32px;
  height: 32px;
  border-radius: var(--r-sm);
  display: grid;
  place-items: center;
  background: transparent;
  border: 1px solid var(--line);
  color: var(--text-soft);
  flex: 0 0 auto;
}

.workspace-glyph .q-icon {
  font-size: 17px;
}

.workspace-title {
  font-size: 12.5px;
  font-weight: 600;
}

.workspace-meta {
  font-size: 10.5px;
  color: var(--text-faint);
  margin-top: 1px;
}

.sidebar-scroll {
  flex: 1;
  overflow-y: auto;
  overflow-x: hidden;
  padding-right: 2px;
  scrollbar-width: thin;
  scrollbar-color: var(--line-strong) transparent;
}

.sidebar-label {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-faint);
  padding: 14px 10px 6px;
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  padding: 10px 11px;
  margin-bottom: 2px;
  border: 1px solid transparent;
  border-radius: var(--r-md);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  text-align: left;
  transition: background var(--t-fast), color var(--t-fast), border-color var(--t-fast);
}

.nav-item:hover {
  background: var(--surface-hover);
  color: var(--text-soft);
}

.nav-item.active {
  background: var(--accent-soft);
  border-color: var(--line-accent);
  color: var(--text);
}

.nav-item.active::before {
  content: "";
  position: absolute;
  left: -1px;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 18px;
  border-radius: 0 3px 3px 0;
  background: var(--accent);
}

.nav-item__icon {
  display: grid;
  place-items: center;
  width: 20px;
  flex: 0 0 auto;
}

.nav-item__icon .q-icon {
  font-size: 18px;
}

.nav-item__label {
  flex: 1;
  font-size: 13px;
  font-weight: 550;
  letter-spacing: -0.01em;
  min-width: 0;
}

.nav-item__meta {
  font-size: 10px;
  font-family: var(--font-mono);
  color: var(--text-faint);
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 5px;
  padding: 1px 5px;
  opacity: 0.85;
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 6px;
  border-top: 1px solid var(--line);
}

.privacy-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 11px;
  border-radius: var(--r-md);
  background: var(--bg);
  border: 1px solid var(--line);
  color: var(--teal);
  min-width: 0;
}

.privacy-card .q-icon {
  font-size: 16px;
  margin-top: 1px;
  flex: 0 0 auto;
  line-height: 1;
}

.privacy-copy {
  flex: 1;
  min-width: 0;
}

.privacy-title {
  font-size: 12px;
  font-weight: 650;
  color: var(--text);
  line-height: 1.3;
  word-break: break-word;
}

.privacy-meta {
  font-size: 10.5px;
  color: var(--text-muted);
  margin-top: 2px;
  line-height: 1.35;
  word-break: break-word;
}

.sidebar-settings {
  display: flex;
  gap: 6px;
  justify-content: flex-end;
}

/* ----------------------------------------------------------------- topbar */
.app-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  height: 100%;
}

.app-topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s-4);
  height: var(--topbar-h);
  padding: 0 var(--s-5);
  border-bottom: 1px solid var(--line);
  background: var(--surface-glass);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
}

.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.topbar-title-wrap {
  min-width: 0;
  padding-left: 2px;
}

.topbar-kicker {
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.07em;
  text-transform: uppercase;
  color: var(--text-faint);
  line-height: 1.2;
}

.topbar-title {
  font-size: 16.5px;
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.2;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.command-trigger {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 220px;
  padding: 9px 12px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--text-muted);
  cursor: pointer;
  transition: border-color var(--t-fast), background var(--t-fast), color var(--t-fast);
}

.command-trigger:hover {
  border-color: var(--line-strong);
  background: var(--surface);
  color: var(--text-soft);
}

.command-trigger .q-icon {
  font-size: 17px;
}

.command-trigger span:not(kbd) {
  flex: 1;
  text-align: left;
  font-size: 12.5px;
}

kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  padding: 2px 6px;
  border-radius: 6px;
  border: 1px solid var(--line-strong);
  background: var(--input-bg);
  color: var(--text-muted);
  font-family: var(--font-mono);
  font-size: 10.5px;
  line-height: 1.4;
  box-shadow: inset 0 -1px 0 rgba(0, 0, 0, 0.15);
}

.provider-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 7px 11px;
  border-radius: var(--r-pill);
  border: 1px solid var(--accent);
  background: var(--accent-soft);
  font-size: 12px;
  color: var(--text);
  max-width: 240px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--amber);
  box-shadow: 0 0 0 3px var(--amber-soft);
  flex: 0 0 auto;
}

.status-dot.is-muted {
  background: var(--text-faint);
  box-shadow: 0 0 0 3px rgba(148, 163, 184, 0.12);
}

.status-dot.is-warning {
  background: var(--amber);
  box-shadow: 0 0 0 3px var(--amber-soft);
}

.status-dot.is-live {
  background: var(--green);
  box-shadow: 0 0 0 3px var(--green-soft);
  animation: pulse-dot 2s ease infinite;
}

@keyframes pulse-dot {
  0%,
  100% {
    box-shadow: 0 0 0 3px var(--green-soft);
  }
  50% {
    box-shadow: 0 0 0 6px rgba(52, 211, 153, 0.08);
  }
}

/* ------------------------------------------------------------ scroll area */
.app-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-width: thin;
  scrollbar-color: var(--line-strong) transparent;
}

/* Quasar scroll-area: force the scroll container to fill its scrollarea
   (NiceGUI applies both `relative-position` and `fit`; `relative-position`
   wins, collapsing the container to height 0 and breaking scrolling). */
.q-scrollarea__container {
  position: absolute;
  inset: 0;
  height: auto;
}

.page-wrap {
  position: relative;
  max-width: var(--content-max);
  margin: 0 auto;
  padding: var(--s-6) var(--s-6) var(--s-10);
  min-height: 100%;
}

.sr-only-tabs {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.app-tab-panels {
  background: transparent !important;
  box-shadow: none !important;
  border: none !important;
  padding: 0 !important;
  min-height: 0;
}

.app-tab-panels > .q-panel {
  display: block;
  width: 100%;
  padding: 0;
  animation: panel-in 280ms var(--ease);
}

.app-tab-panels .q-tab-panel {
  width: 100%;
  min-height: 100%;
  padding: 0;
}

.app-tab-panels .q-tab-panel > * {
  width: 100%;
}

@keyframes panel-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

/* ==========================================================================
   4 · Buttons
   ========================================================================== */
.q-btn {
  border-radius: var(--r-sm);
  font-weight: 600;
  letter-spacing: -0.01em;
  text-transform: none;
  transition: background var(--t-fast), color var(--t-fast), transform var(--t-fast),
    box-shadow var(--t-fast), border-color var(--t-fast);
}

/* Quasar's round buttons stay circular — our generic radius must not win. */
.q-btn--round {
  border-radius: 50%;
}

.q-btn:active {
  transform: translateY(1px);
}

.btn-primary,
.btn-primary.q-btn {
  background: linear-gradient(
    180deg,
    var(--accent-deep),
    var(--accent-deeper)
  ) !important;
  color: #fff !important;
  box-shadow: 0 6px 18px rgba(79, 70, 229, 0.28);
}

.btn-primary:hover {
  background: linear-gradient(
    180deg,
    var(--accent-deep),
    var(--accent-deeper)
  ) !important;
  box-shadow: 0 8px 22px rgba(79, 70, 229, 0.36);
}

.btn-secondary,
.btn-secondary.q-btn {
  background: var(--surface) !important;
  color: var(--text) !important;
  border: 1px solid var(--line-strong) !important;
}

.btn-secondary:hover {
  background: var(--surface-hover) !important;
  border-color: var(--line-strong) !important;
}

.btn-ghost,
.btn-ghost.q-btn {
  background: transparent !important;
  color: var(--text-muted) !important;
  border: 1px solid transparent !important;
}

.btn-ghost:hover {
  background: var(--surface-hover) !important;
  color: var(--text) !important;
  border-color: var(--line) !important;
}

.btn-danger,
.btn-danger.q-btn {
  background: var(--rose-soft) !important;
  color: var(--rose) !important;
  border: 1px solid rgba(251, 113, 133, 0.3) !important;
}

.btn-primary:disabled,
.btn-secondary:disabled,
.btn-ghost:disabled,
.btn-danger:disabled {
  opacity: 0.45;
  box-shadow: none;
  cursor: not-allowed;
  transform: none;
}

.topbar-icon {
  width: 36px;
  height: 36px;
  min-height: 36px;
  padding: 0;
}

.send-button {
  width: 40px;
  height: 40px;
  min-height: 40px;
  padding: 0;
  border-radius: 12px !important;
  background: linear-gradient(
    145deg,
    var(--accent-deep),
    var(--accent-deeper)
  ) !important;
  color: #fff !important;
  box-shadow: 0 6px 16px rgba(79, 70, 229, 0.3);
}

.send-button:hover {
  box-shadow: 0 8px 20px rgba(99, 102, 241, 0.4);
}

.send-button:disabled {
  opacity: 0.45;
  box-shadow: none;
}

/* ==========================================================================
   5 · Page structure — header · metrics · cards · grids
   ========================================================================== */
.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--s-5);
  margin-bottom: var(--s-6);
  flex-wrap: wrap;
}

.page-heading {
  min-width: 0;
  max-width: 640px;
}

.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 8px;
}

.eyebrow .q-icon {
  font-size: 14px;
}

.page-title {
  font-size: clamp(22px, 2.4vw, 28px);
  font-weight: 750;
  letter-spacing: -0.035em;
  line-height: 1.15;
  color: var(--text);
}

.page-subtitle {
  margin-top: 8px;
  font-size: 13.5px;
  line-height: 1.55;
  color: var(--text-muted);
  max-width: 56ch;
}

.page-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--s-3);
  margin-bottom: var(--s-5);
}

.metric-card {
  position: relative;
  overflow: hidden;
  padding: 16px 16px 14px;
  border-radius: var(--r-lg);
  border: 1px solid var(--line);
  background: var(--surface);
  min-width: 0;
}

.metric-card::after {
  content: none;
}

.metric-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.metric-label {
  font-size: 11px;
  font-weight: 650;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--text-faint);
}

.metric-icon {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  display: grid;
  place-items: center;
  background: transparent;
  border: 1px solid var(--line);
  color: var(--text-soft);
}

.metric-card.tone-violet .metric-icon {
  background: var(--accent-soft);
  border-color: transparent;
  color: var(--accent);
}

.metric-card.tone-cyan .metric-icon {
  background: var(--cyan-soft);
  border-color: transparent;
  color: var(--cyan);
}

.metric-card.tone-green .metric-icon {
  background: var(--green-soft);
  border-color: transparent;
  color: var(--green);
}

.metric-card.tone-amber .metric-icon {
  background: var(--amber-soft);
  border-color: transparent;
  color: var(--amber);
}

.metric-card.tone-rose .metric-icon {
  background: var(--rose-soft);
  border-color: transparent;
  color: var(--rose);
}

.metric-icon .q-icon {
  font-size: 16px;
}

.metric-value {
  font-size: 26px;
  font-weight: 750;
  letter-spacing: -0.04em;
  line-height: 1.1;
  color: var(--text);
}

.metric-meta {
  margin-top: 4px;
  font-size: 11.5px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.split-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);
  gap: var(--s-4);
  align-items: start;
}

.stack {
  display: flex;
  flex-direction: column;
  gap: var(--s-4);
  min-width: 0;
}

.surface-card {
  padding: 20px;
  border-radius: var(--r-lg);
  border: 1px solid var(--line);
  background: var(--bg);
  box-shadow: none;
  min-width: 0;
}

.surface-card--accent {
  background: var(--bg);
  border-color: var(--line);
}

.surface-card--muted {
  background: var(--bg);
}

.section-head {
  margin-bottom: 16px;
}

.section-title {
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--text);
}

.section-copy {
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--text-muted);
  line-height: 1.45;
}

.section-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--text-faint);
}

.form-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.flex-1 {
  flex: 1;
  min-width: 160px;
}

.w-full {
  width: 100%;
}

.w-24 {
  width: 96px;
}

.w-48 {
  width: 200px;
}

.pb-1 {
  padding-bottom: 4px;
}

.helper-text {
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.45;
}

.helper-text.is-error {
  color: var(--rose);
}

.hint-line {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--r-sm);
  background: var(--bg);
  border: 1px solid var(--line);
  color: var(--text-muted);
  font-size: 12px;
  line-height: 1.4;
  min-width: 0;
}

.hint-line .q-icon {
  font-size: 15px;
  color: var(--teal);
  margin-top: 1px;
  flex: 0 0 auto;
  line-height: 1;
}

.hint-line > *:not(.q-icon) {
  min-width: 0;
}

/* ==========================================================================
   6 · Chips · badges · empty states
   ========================================================================== */
.chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--r-pill);
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--text-soft);
  font-size: 11.5px;
  font-weight: 550;
  line-height: 1.35;
  max-width: 100%;
}

.chip .q-icon {
  font-size: 13px;
  flex: 0 0 auto;
}

.chip--green {
  background: var(--green-soft);
  border-color: rgba(52, 211, 153, 0.28);
  color: var(--green);
}

.chip--amber {
  background: var(--amber-soft);
  border-color: rgba(251, 191, 36, 0.28);
  color: var(--amber);
}

.chip--cyan {
  background: var(--cyan-soft);
  border-color: rgba(34, 211, 238, 0.28);
  color: var(--cyan);
}

.chip--rose,
.chip--pink {
  background: var(--rose-soft);
  border-color: rgba(251, 113, 133, 0.28);
  color: var(--rose);
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: var(--s-8) var(--s-5);
  gap: 8px;
}

.empty-icon {
  width: 56px;
  height: 56px;
  border-radius: 18px;
  display: grid;
  place-items: center;
  margin-bottom: 6px;
  background: var(--bg);
  border: 1px solid var(--line);
  color: var(--text-soft);
}

.empty-icon .q-icon {
  font-size: 26px;
}

.empty-title {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.empty-copy {
  font-size: 13px;
  color: var(--text-muted);
  max-width: 42ch;
  line-height: 1.5;
}

.empty-action {
  margin-top: 12px;
}

/* ==========================================================================
   7 · Forms · dropzone · tables
   ========================================================================== */
.dropzone {
  border-radius: var(--r-md) !important;
}

.dropzone .q-uploader__header {
  padding: 12px 14px !important;
}

.data-table {
  border-radius: var(--r-md);
  overflow: hidden;
  border: 1px solid var(--line);
  background: var(--surface);
}

.data-table .q-table {
  border-radius: inherit;
}

.table-shell {
  overflow: hidden;
  border-radius: var(--r-md);
}

/* ==========================================================================
   8 · Command palette
   ========================================================================== */
.command-card {
  width: min(560px, calc(100vw - 32px));
  padding: 0 !important;
  border-radius: var(--r-lg) !important;
  overflow: hidden;
  border: 1px solid var(--line-strong) !important;
  box-shadow: var(--shadow-3) !important;
  background: var(--surface) !important;
}

.command-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
  background: var(--surface);
}

.command-head > .q-icon {
  color: var(--text-faint);
}

.command-search .q-field__control {
  min-height: 28px !important;
  padding: 0 !important;
}

.command-search .q-field__control-container {
  color: var(--text) !important;
  font-size: 14.5px;
}

.command-body {
  max-height: min(420px, 55vh);
  overflow-y: auto;
  padding: 8px;
  scrollbar-width: thin;
  scrollbar-color: var(--line-strong) transparent;
}

.command-item {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid transparent;
  border-radius: var(--r-md);
  background: transparent;
  color: var(--text-soft);
  cursor: pointer;
  text-align: left;
  transition: background var(--t-fast), border-color var(--t-fast);
}

.command-item:hover,
.command-item:focus-visible,
.command-item.is-selected {
  background: var(--surface-hover);
  border-color: var(--line);
  color: var(--text);
}

.command-item.is-selected {
  box-shadow: inset 2px 0 0 var(--accent);
}

.command-group {
  display: block;
  padding: 10px 12px 4px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-faint);
}

.command-item__icon {
  width: 32px;
  height: 32px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  background: var(--surface);
  border: 1px solid var(--line);
  color: var(--accent);
  flex: 0 0 auto;
}

.command-item__icon .q-icon {
  font-size: 16px;
}

.command-item__label {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.command-item__label > div:first-child,
.command-item__label > span:first-child {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text);
  letter-spacing: -0.01em;
}

.command-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
  border-top: 1px solid var(--line);
  background: var(--surface);
  font-size: 11.5px;
  color: var(--text-faint);
}

.command-footer span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

/* ==========================================================================
   9 · Chat — layout · composer · messages
   ========================================================================== */
.chat-page {
  display: flex;
  flex-direction: column;
  min-height: calc(100dvh - var(--topbar-h));
}

.chat-surface {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  border-radius: var(--r-xl);
  border: 1px solid var(--line);
  background: var(--surface);
  box-shadow: none;
  overflow: hidden;
}

.chat-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--line);
  background: var(--surface);
  flex-wrap: wrap;
}

.chat-toolbar__left,
.chat-toolbar__right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  min-width: 0;
}

.chat-title {
  font-size: 13.5px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

.mode-strip {
  display: inline-flex;
  padding: 3px;
  gap: 2px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: var(--surface);
}

.mode-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 11px;
  border: 1px solid transparent;
  border-radius: var(--r-sm);
  background: transparent;
  color: var(--text-muted);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background var(--t-fast), color var(--t-fast), border-color var(--t-fast);
}

.mode-chip .q-icon {
  font-size: 15px;
}

.mode-chip:hover {
  color: var(--text-soft);
  background: var(--surface-hover);
}

.mode-chip.active {
  background: var(--accent-soft);
  border-color: var(--line-accent);
  color: var(--text);
  box-shadow: 0 1px 0 rgba(255, 255, 255, 0.03);
}

.chat-scroll {
  flex: 1;
  min-height: 220px;
  max-height: calc(100vh - 280px);
}

/* When on the chat panel, drop the topbar chrome and let chat fill the screen.
   Sidebar visibility is handled by the existing .sidebar-collapsed class. */
.app-root.panel-chat .topbar-title-wrap,
.app-root.panel-chat .command-trigger,
.app-root.panel-chat .provider-pill,
.app-root.panel-chat .topbar-right > .q-btn {
  display: none !important;
}
.app-root.panel-chat .app-topbar {
  height: var(--topbar-h) !important;
  padding: 0 12px !important;
  border-bottom: none !important;
  background: transparent !important;
  backdrop-filter: none !important;
}
.app-root.panel-chat .app-scroll {
  width: 100% !important;
}
.app-root.panel-chat .page-wrap {
  max-width: none !important;
  width: 100% !important;
  padding: 0 !important;
  margin: 0 !important;
}
.app-root.panel-chat .chat-page {
  min-height: calc(100dvh - var(--topbar-h)) !important;
  width: 100% !important;
}

.app-root.panel-chat .chat-toolbar {
  background: transparent;
  border-bottom: 1px solid var(--line);
}
.app-root.panel-chat .chat-surface {
  border: none !important;
  border-radius: 0 !important;
  width: 100% !important;
  max-width: none !important;
  background: transparent !important;
  box-shadow: none !important;
}
.app-root.panel-chat .chat-scroll {
  max-height: none !important;
}
.app-root.panel-chat .chat-list {
  max-width: 820px !important;
  margin: 0 auto !important;
}

/* Mode toggle + dropdown (replaces the mode strip and toolbar left items). */
.mode-toggle {
  min-width: 0;
}
.mode-toggle .chat-title {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 120px;
}
.mode-toggle .q-ml-xs {
  margin-left: 4px;
  font-size: 16px;
  opacity: 0.8;
}
.mode-menu {
  min-width: 260px;
}
.mode-menu-item {
  font-size: 13px;
}
.mode-menu-item.active {
  background: var(--accent-soft);
  color: var(--text);
}
.mode-menu-item--info {
  pointer-events: none;
  opacity: 0.75;
}
.mode-menu-item .text-caption {
  font-size: 11px;
}

.chat-list {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 22px 20px 12px;
  max-width: 820px;
  margin: 0 auto;
  width: 100%;
}

/* empty hero */
.chat-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: 36px 20px 28px;
  gap: 10px;
}

.chat-empty-mark {
  width: 64px;
  height: 64px;
  border-radius: 22px;
  display: grid;
  place-items: center;
  margin: 8px 0 4px;
  color: #fff;
  background:
    linear-gradient(145deg, var(--accent-deep), #4338ca 50%, #0e7490);
  box-shadow: var(--glow-accent);
}

.chat-empty-mark .q-icon {
  font-size: 30px;
}

.chat-empty-title {
  margin: 4px 0 0;
  font-size: clamp(22px, 3vw, 28px);
  font-weight: 750;
  letter-spacing: -0.035em;
  line-height: 1.2;
}

.chat-empty-title span {
  background: linear-gradient(90deg, var(--accent), var(--teal));
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

.chat-empty-copy {
  font-size: 13.5px;
  color: var(--text-muted);
  max-width: 46ch;
  line-height: 1.55;
}

.suggestion-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  width: 100%;
  max-width: 640px;
  margin-top: 18px;
}

.suggestion-card {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 13px 14px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--text-soft);
  cursor: pointer;
  text-align: left;
  transition: border-color var(--t-fast), background var(--t-fast), transform var(--t-fast);
}

.suggestion-card:hover {
  border-color: var(--line-accent);
  background: var(--surface-hover);
  transform: translateY(-1px);
}

.suggestion-icon {
  width: 32px;
  height: 32px;
  border-radius: 10px;
  display: grid;
  place-items: center;
  background: var(--accent-soft);
  color: var(--accent);
  flex: 0 0 auto;
}

.suggestion-icon .q-icon {
  font-size: 16px;
}

.suggestion-copy {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.suggestion-title {
  font-size: 12.5px;
  font-weight: 650;
  color: var(--text);
  letter-spacing: -0.01em;
}

.suggestion-meta {
  font-size: 11.5px;
  color: var(--text-muted);
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* messages */
.message {
  display: flex;
  gap: 12px;
  max-width: 100%;
  animation: msg-in 240ms var(--ease);
}

@keyframes msg-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: none;
  }
}

.message--user {
  justify-content: flex-end;
}

.message--user .message-body {
  max-width: min(640px, 88%);
}

.message--assistant .message-body {
  max-width: min(720px, 94%);
}

.message-avatar {
  width: 32px;
  height: 32px;
  border-radius: 11px;
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  color: #fff;
  background: linear-gradient(145deg, var(--accent-deep), #4338ca);
  box-shadow: 0 4px 12px rgba(99, 102, 241, 0.25);
}

.message-avatar .q-icon {
  font-size: 16px;
}

.message-body {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.message-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 4px;
}

.message-name {
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 0.02em;
  color: var(--text-muted);
  text-transform: uppercase;
}

.message-copy {
  width: 28px;
  height: 28px;
  min-height: 28px;
  padding: 0;
}

.message-bubble {
  padding: 14px 16px;
  border-radius: var(--r-lg);
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--text-soft);
  font-size: 13.5px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.message--user .message-bubble {
  background:
    linear-gradient(160deg, rgba(129, 140, 248, 0.18), rgba(99, 102, 241, 0.08)),
    var(--surface);
  border-color: var(--line-accent);
  color: var(--text);
}

.message--assistant .message-bubble {
  background: var(--surface);
}

.message-bubble.is-error {
  background: var(--rose-soft);
  border-color: rgba(251, 113, 133, 0.35);
  color: var(--text);
}

.message-markdown {
  font-size: inherit;
  line-height: inherit;
  color: inherit;
}

.message-markdown > :first-child {
  margin-top: 0;
}

.message-markdown > :last-child {
  margin-bottom: 0;
}

.message-markdown h1,
.message-markdown h2,
.message-markdown h3,
.message-markdown h4 {
  color: var(--text);
  letter-spacing: -0.02em;
  line-height: 1.3;
  margin: 1.1em 0 0.45em;
}

.message-markdown h1 {
  font-size: 1.35em;
}
.message-markdown h2 {
  font-size: 1.2em;
}
.message-markdown h3 {
  font-size: 1.08em;
}

.message-markdown p {
  margin: 0.55em 0;
}

.message-markdown ul,
.message-markdown ol {
  margin: 0.5em 0;
  padding-left: 1.35em;
}

.message-markdown li {
  margin: 0.28em 0;
}

.message-markdown blockquote {
  margin: 0.7em 0;
  padding: 8px 14px;
  border-left: 3px solid var(--accent);
  background: var(--accent-soft);
  border-radius: 0 var(--r-sm) var(--r-sm) 0;
  color: var(--text-soft);
}

.message-markdown code {
  font-family: var(--font-mono);
  font-size: 0.9em;
  padding: 0.12em 0.4em;
  border-radius: 5px;
  background: var(--surface);
  border: 1px solid var(--line);
}

.message-markdown pre {
  margin: 0.75em 0;
  padding: 12px 14px;
  border-radius: var(--r-md);
  background: var(--surface);
  border: 1px solid var(--line);
  overflow-x: auto;
  font-size: 12.5px;
  line-height: 1.5;
}

body:not(.body--dark) .message-markdown pre {
  background: var(--surface-2);
}

.message-markdown pre code {
  padding: 0;
  border: none;
  background: transparent;
  color: #d6deeb;
}

body:not(.body--dark) .message-markdown pre code {
  color: var(--text);
}

.message-markdown table {
  display: block;
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  border-collapse: collapse;
  margin: 0.75em 0;
  font-size: 0.95em;
}

.message-markdown th,
.message-markdown td {
  border: 1px solid var(--line);
  padding: 7px 10px;
  text-align: left;
  white-space: normal;
}

.message-markdown th {
  background: var(--surface);
  color: var(--text);
  font-weight: 650;
}

.message-markdown a {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 2px;
}

.message-markdown hr {
  border: none;
  border-top: 1px solid var(--line);
  margin: 1em 0;
}

.math-block {
  display: block;
  margin: 0.85em 0;
  padding: 10px 12px;
  overflow-x: auto;
  text-align: center;
  border-radius: var(--r-sm);
  background: var(--surface);
  border: 1px solid var(--line);
}

.math-inline {
  display: inline;
}

.thinking-line {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: var(--r-pill);
  background: var(--surface);
  border: 1px solid var(--line);
  color: var(--text-muted);
  font-size: 12.5px;
  font-weight: 550;
  width: fit-content;
}

.thinking-dots {
  display: inline-flex;
  gap: 4px;
}

.thinking-dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--accent);
  animation: think 1.2s ease infinite;
}

.thinking-dots i:nth-child(2) {
  animation-delay: 0.15s;
}
.thinking-dots i:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes think {
  0%,
  80%,
  100% {
    opacity: 0.3;
    transform: translateY(0);
  }
  40% {
    opacity: 1;
    transform: translateY(-3px);
  }
}

.message-tools {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 2px;
}

.message-note {
  font-size: 11.5px;
  color: var(--text-faint);
  padding: 4px 8px;
  border-radius: var(--r-xs);
  background: var(--surface);
  border: 1px solid var(--line);
  width: fit-content;
}

.message-note.is-warning {
  color: var(--amber);
  background: var(--amber-soft);
  border-color: rgba(251, 191, 36, 0.25);
}

.message-note.is-error {
  color: var(--rose);
  background: var(--rose-soft);
  border-color: rgba(251, 113, 133, 0.25);
}

/* artifacts — plots & documents */
.graph-img {
  width: 100%;
  max-width: 560px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: #fff;
  cursor: zoom-in;
  transition: transform var(--t-fast), box-shadow var(--t-fast);
}

.graph-img:hover {
  transform: translateY(-1px);
  box-shadow: var(--shadow-2);
}

.graph-dialog {
  width: min(880px, calc(100vw - 40px));
  padding: 16px !important;
}

.graph-dialog__title {
  font-size: 13px;
  font-weight: 700;
  margin-bottom: 12px;
  letter-spacing: -0.01em;
}

.doc-links {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: linear-gradient(145deg, var(--cyan-soft), transparent 60%), var(--surface);
}

.doc-links__icon {
  color: var(--cyan);
  font-size: 18px;
  margin-right: 2px;
}

.doc-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 11px;
  border-radius: var(--r-pill);
  border: 1px solid var(--line-strong);
  background: var(--surface);
  color: var(--text-soft);
  font-size: 12px;
  font-weight: 600;
  text-decoration: none !important;
  transition: border-color var(--t-fast), color var(--t-fast), background var(--t-fast);
}

.doc-link:hover {
  border-color: var(--line-accent);
  color: var(--accent);
  background: var(--accent-soft);
}

/* composer */
.composer-wrap {
  border-top: 1px solid var(--line);
  background:
    linear-gradient(180deg, transparent, rgba(129, 140, 248, 0.04)),
    var(--surface);
  padding: 12px 14px 10px;
}

.composer-shell {
  border-radius: var(--r-lg);
  border: 1px solid var(--line-strong);
  background: var(--surface);
  padding: 12px 14px 10px;
  box-shadow: var(--shadow-1);
  transition: border-color var(--t-fast), box-shadow var(--t-fast);
}

.composer-shell:focus-within {
  border-color: var(--line-accent);
  box-shadow: var(--glow-accent);
}

.composer-input textarea {
  min-height: 44px !important;
  max-height: 160px;
  font-size: 14px;
  line-height: 1.5;
  color: var(--text);
}

.composer-input .q-field__control {
  min-height: 44px !important;
  padding: 0 !important;
}

.composer-input .q-field__control-container {
  padding: 0 !important;
}

.composer-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 8px;
}

.composer-left,
.composer-right {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.composer-mode {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: var(--r-pill);
  background: var(--accent-soft);
  border: 1px solid var(--line-accent);
  color: var(--accent);
  font-size: 11.5px;
  font-weight: 650;
}

.composer-mode .q-icon {
  font-size: 14px;
}

.composer-hint,
.composer-status {
  font-size: 11px;
  color: var(--text-faint);
}

.composer-status:empty {
  display: none;
}

/* ==========================================================================
   10 · Panels — mastery · timeline · quiz · ops
   ========================================================================== */
.mastery-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
}

.mastery-card {
  padding: 14px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: var(--surface);
  min-width: 0;
}

.mastery-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.mastery-topic {
  font-size: 13px;
  font-weight: 650;
  color: var(--text);
  letter-spacing: -0.01em;
  min-width: 0;
}

.mastery-pct {
  font-size: 15px;
  font-weight: 750;
  letter-spacing: -0.03em;
  color: var(--accent);
  flex: 0 0 auto;
}

.mastery-meta {
  font-size: 11px;
  color: var(--text-faint);
}

.weak-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.timeline {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.timeline-week {
  border: 1px solid var(--line);
  border-radius: var(--r-md);
  background: var(--surface);
  overflow: hidden;
}

.timeline-week-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 14px;
  border-bottom: 1px solid var(--line);
  background: var(--surface);
}

.timeline-week-title {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  font-weight: 700;
}

.week-marker {
  display: inline-grid;
  place-items: center;
  min-width: 28px;
  height: 28px;
  padding: 0 7px;
  border-radius: 9px;
  background: var(--accent-soft);
  border: 1px solid var(--line-accent);
  color: var(--accent);
  font-size: 11px;
  font-weight: 750;
  font-family: var(--font-mono);
}

.session-row {
  display: grid;
  grid-template-columns: 88px minmax(0, 1.2fr) minmax(0, 1fr) 64px;
  gap: 10px;
  align-items: center;
  padding: 11px 14px;
  border-bottom: 1px solid var(--line);
  transition: background var(--t-fast);
}

.session-row:last-child {
  border-bottom: none;
}

.session-row:hover {
  background: var(--surface-hover);
}

.session-day {
  font-size: 11.5px;
  font-family: var(--font-mono);
  color: var(--text-faint);
}

.session-topic {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
}

.session-focus {
  font-size: 12px;
  color: var(--text-muted);
}

.session-due {
  font-size: 11.5px;
  font-family: var(--font-mono);
  color: var(--teal);
  text-align: right;
}

/* quiz */
.quiz-shell {
  margin-top: 16px;
}

.quiz-stage {
  padding: 22px !important;
}

.quiz-topline {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 18px;
}

.quiz-progress-wrap {
  flex: 1;
  min-width: 0;
}

.quiz-progress-meta {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
}

.quiz-question {
  font-size: clamp(16px, 2vw, 19px);
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.4;
  color: var(--text);
  margin-bottom: 16px;
}

.quiz-choices {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 16px;
}

.quiz-choices .q-radio {
  padding: 11px 14px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: var(--surface);
  transition: border-color var(--t-fast), background var(--t-fast);
}

.quiz-choices .q-radio:hover {
  border-color: var(--line-strong);
  background: var(--surface-hover);
}

.quiz-choices .q-radio.q-radio--selected {
  border-color: var(--line-accent);
  background: var(--accent-soft);
}

.quiz-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.feedback-card {
  margin-top: 14px;
  padding: 14px 16px;
  border-radius: var(--r-md);
  border: 1px solid var(--line);
  background: var(--surface);
}

.feedback-card.is-correct {
  border-color: rgba(52, 211, 153, 0.35);
  background: var(--green-soft);
}

.feedback-card.is-wrong {
  border-color: rgba(251, 113, 133, 0.35);
  background: var(--rose-soft);
}

.quiz-feedback {
  font-size: 13px;
  color: var(--text-soft);
  line-height: 1.55;
}

/* ==========================================================================
   11 · Responsive
   ========================================================================== */
@media (max-width: 1100px) {
  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .split-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .session-row {
    grid-template-columns: 72px minmax(0, 1fr);
  }

  .session-focus,
  .session-due {
    display: none;
  }
}

/* Below desktop the search trigger keeps only its icon so the topbar never
   wraps its label onto a second line. */
@media (max-width: 1100px) {
  .command-trigger {
    min-width: 0;
    width: 40px;
    height: 40px;
    flex: 0 0 40px;
    padding: 0;
    justify-content: center;
  }

  .command-trigger > *:not(.q-icon) {
    display: none;
  }
}

@media (max-width: 760px) {
  .app-root,
  .app-root.sidebar-collapsed,
  .app-root.panel-chat {
    grid-template-columns: minmax(0, 1fr);
  }

  .app-sidebar {
    position: fixed;
    inset: 0 auto 0 0;
    width: min(280px, 86vw);
    transform: translateX(-105%);
    opacity: 1;
    visibility: hidden;
    pointer-events: auto;
    box-shadow: var(--shadow-3);
    transition: transform var(--t-med), visibility 0s linear var(--t-med);
  }

  .app-root.sidebar-collapsed .app-sidebar {
    opacity: 1;
    visibility: hidden;
    pointer-events: auto;
    transform: translateX(-105%);
  }

  body.mobile-sidebar-open .app-sidebar {
    visibility: visible;
    transform: translateX(0);
    transition: transform var(--t-med);
  }

  .mobile-scrim {
    display: none;
  }

  body.mobile-sidebar-open .mobile-scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 25;
    background: rgba(0, 0, 0, 0.45);
    backdrop-filter: blur(2px);
  }

  .app-topbar {
    padding: 0 12px;
  }

  .provider-pill {
    max-width: 120px;
  }

  /* On phones the provider keeps its status dot, not its name — the panel
     heading below already says where the user is. */
  .provider-pill > *:not(.status-dot):not(.q-icon) {
    display: none;
  }

  .page-wrap {
    padding: 16px 14px 32px;
  }

  .page-header {
    flex-direction: column;
    align-items: flex-start;
  }

  .suggestion-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .mode-chip span {
    display: none;
  }

  .mode-chip {
    width: 32px;
    padding: 7px;
    justify-content: center;
  }

  .chat-list {
    padding: 16px 12px 8px;
  }

  .message--user .message-body,
  .message--assistant .message-body {
    max-width: 100%;
  }

  .composer-hint {
    display: none;
  }

  .metric-value {
    font-size: 22px;
  }
}

@media (max-width: 480px) {
  .metric-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .workspace-card,
  .privacy-card {
    display: none;
  }
}

/* ==========================================================================
   12 · Accessibility & motion
   ========================================================================== */
.skip-link {
  position: fixed;
  top: 10px;
  left: 10px;
  z-index: 1000;
  padding: 9px 14px;
  border-radius: var(--r-sm);
  color: #fff;
  background: var(--accent-deep);
  font-size: 12px;
  font-weight: 650;
  text-decoration: none;
  transform: translateY(-180%);
  transition: transform 140ms var(--ease);
  box-shadow: var(--shadow-2);
}

.skip-link:focus {
  transform: translateY(0);
}

/* utility */
.text-xs {
  font-size: 12px;
}

.text-sm {
  font-size: 13px;
}

.text-cyan-400 {
  color: var(--cyan);
}

.whitespace-pre-wrap {
  white-space: pre-wrap;
}

.panel-markdown {
  font-size: inherit;
  color: inherit;
}

.panel-markdown > :first-child {
  margin-top: 0;
}

.panel-markdown > :last-child {
  margin-bottom: 0;
}

@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    scroll-behavior: auto !important;
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
}
""" + _code_highlight_css()
