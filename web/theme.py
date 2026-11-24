"""Design system for the Agentic AI desktop workspace.

The app intentionally keeps its visual layer in one place.  Panels compose
semantic classes defined here instead of carrying their own colour palette and
spacing decisions.  The visual language borrows the restraint of shadcn/ui,
the conversation focus of the Vercel AI chat template, and the operational
density of Open WebUI without copying any of their source.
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
   Tokens
   ========================================================================== */
:root {
  --app-bg: #07090e;
  --app-bg-soft: #0a0d14;
  --app-surface: #0e121b;
  --app-surface-2: #131824;
  --app-surface-3: #19202e;
  --app-surface-hover: #1b2231;
  --app-border: rgba(148, 163, 184, 0.14);
  --app-border-strong: rgba(148, 163, 184, 0.24);
  --app-text: #f1f4fa;
  --app-text-soft: #cbd4e4;
  --app-muted: #8d99ad;
  --app-dim: #657086;
  --app-accent: #7c6cff;
  --app-accent-soft: rgba(124, 108, 255, 0.14);
  --app-cyan: #48d9ec;
  --app-cyan-soft: rgba(72, 217, 236, 0.12);
  --app-green: #38d59d;
  --app-green-soft: rgba(56, 213, 157, 0.12);
  --app-amber: #f5b84b;
  --app-amber-soft: rgba(245, 184, 75, 0.13);
  --app-pink: #fb7185;
  --app-pink-soft: rgba(251, 113, 133, 0.12);
  --app-input: rgba(255, 255, 255, 0.075);
  --app-radius: 16px;
  --app-radius-sm: 11px;
  --app-header-height: 70px;
  --app-shadow: 0 22px 70px rgba(0, 0, 0, 0.34);
  --app-shadow-soft: 0 12px 34px rgba(0, 0, 0, 0.18);
  --app-sidebar-width: 252px;
  --app-font: "Inter", "Segoe UI Variable", "Segoe UI", system-ui, -apple-system,
    BlinkMacSystemFont, sans-serif;
}

body:not(.body--dark) {
  --app-bg: #f5f6fb;
  --app-bg-soft: #eef0f7;
  --app-surface: #ffffff;
  --app-surface-2: #f7f8fc;
  --app-surface-3: #eef1f7;
  --app-surface-hover: #f0f2f9;
  --app-border: #e1e5ee;
  --app-border-strong: #cfd6e3;
  --app-text: #171c28;
  --app-text-soft: #374052;
  --app-muted: #647087;
  --app-dim: #8b96a9;
  --app-accent: #6554e8;
  --app-accent-soft: rgba(101, 84, 232, 0.09);
  --app-cyan: #078ca2;
  --app-cyan-soft: rgba(7, 140, 162, 0.09);
  --app-green: #0d9b70;
  --app-green-soft: rgba(13, 155, 112, 0.09);
  --app-amber: #b87409;
  --app-amber-soft: rgba(184, 116, 9, 0.09);
  --app-pink: #d43a56;
  --app-pink-soft: rgba(212, 58, 86, 0.08);
  --app-input: #f8f9fc;
  --app-shadow: 0 22px 60px rgba(25, 33, 52, 0.1);
  --app-shadow-soft: 0 10px 30px rgba(25, 33, 52, 0.06);
}

/* ==========================================================================
   Base
   ========================================================================== */
html,
body {
  height: 100%;
}

body {
  margin: 0;
  overflow: hidden;
  color: var(--app-text);
  background:
    radial-gradient(circle at 78% -10%, rgba(124, 108, 255, 0.11), transparent 34%),
    radial-gradient(circle at 14% 110%, rgba(72, 217, 236, 0.06), transparent 36%),
    var(--app-bg);
  font-family: var(--app-font);
  font-synthesis-weight: none;
  text-rendering: optimizeLegibility;
  -webkit-font-smoothing: antialiased;
}

* {
  box-sizing: border-box;
}

::selection {
  color: #fff;
  background: rgba(124, 108, 255, 0.62);
}

button,
input,
textarea,
select {
  font: inherit;
}

:focus-visible {
  outline: 2px solid var(--app-accent);
  outline-offset: 2px;
}

.nicegui-content {
  padding: 0 !important;
}

.q-page {
  min-height: 0;
}

/* ==========================================================================
   App shell
   ========================================================================== */
.app-root {
  display: grid;
  grid-template-columns: var(--app-sidebar-width) minmax(0, 1fr);
  height: 100vh;
  width: 100%;
  overflow: hidden;
  transition: grid-template-columns 220ms cubic-bezier(0.22, 1, 0.36, 1);
}

.app-root.sidebar-collapsed {
  grid-template-columns: 82px minmax(0, 1fr);
}

.app-sidebar {
  position: relative;
  z-index: 40;
  min-width: 0;
  height: 100vh;
  overflow: hidden;
  border-right: 1px solid var(--app-border);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.025), transparent 24%),
    color-mix(in srgb, var(--app-bg-soft) 92%, transparent);
  backdrop-filter: blur(22px);
  transition:
    width 220ms cubic-bezier(0.22, 1, 0.36, 1),
    transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
}

.sidebar-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: 18px 14px 14px;
  gap: 18px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 11px;
  min-height: 44px;
  padding: 2px 6px;
  overflow: hidden;
  white-space: nowrap;
}

.brand-mark {
  position: relative;
  display: flex;
  flex: 0 0 38px;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 12px;
  color: #fff;
  background:
    radial-gradient(circle at 28% 20%, rgba(255, 255, 255, 0.38), transparent 42%),
    linear-gradient(135deg, #7c6cff, #4ca7ff 56%, #3de0cf);
  box-shadow: 0 8px 24px rgba(94, 87, 255, 0.28);
}

.brand-mark::after {
  position: absolute;
  inset: -4px;
  z-index: -1;
  border-radius: 15px;
  background: linear-gradient(135deg, rgba(124, 108, 255, 0.34), transparent 65%);
  content: "";
  filter: blur(9px);
}

.brand-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.2;
}

.brand-title {
  color: var(--app-text);
  font-size: 15px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.brand-kicker {
  margin-top: 3px;
  color: var(--app-muted);
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.11em;
  text-transform: uppercase;
}

.workspace-card {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 48px;
  padding: 9px 10px;
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.035), transparent);
  white-space: nowrap;
}

.workspace-glyph {
  display: flex;
  flex: 0 0 29px;
  align-items: center;
  justify-content: center;
  width: 29px;
  height: 29px;
  border-radius: 8px;
  color: var(--app-cyan);
  background: var(--app-cyan-soft);
}

.workspace-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 1px;
}

.workspace-title {
  overflow: hidden;
  color: var(--app-text-soft);
  font-size: 11.5px;
  font-weight: 600;
  text-overflow: ellipsis;
}

.workspace-meta {
  color: var(--app-dim);
  font-size: 10.5px;
}

.sidebar-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  margin: 0 -4px;
  padding: 0 4px;
}

.sidebar-label {
  margin: 4px 10px 7px;
  color: var(--app-dim);
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.13em;
  text-transform: uppercase;
  white-space: nowrap;
}

.sidebar-nav {
  display: flex;
  flex-direction: column;
  gap: 3px;
  width: 100%;
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 11px;
  width: 100%;
  min-height: 40px;
  padding: 0 10px;
  overflow: hidden;
  border: 1px solid transparent;
  border-radius: 10px;
  color: var(--app-muted);
  background: transparent;
  text-align: left;
  cursor: pointer;
  white-space: nowrap;
  transition:
    color 150ms ease,
    background 150ms ease,
    border-color 150ms ease,
    transform 150ms ease;
}

.nav-item:hover {
  color: var(--app-text-soft);
  background: color-mix(in srgb, var(--app-surface-3) 72%, transparent);
}

.nav-item.active {
  color: var(--app-text);
  border-color: rgba(124, 108, 255, 0.22);
  background:
    linear-gradient(90deg, rgba(124, 108, 255, 0.17), rgba(124, 108, 255, 0.035)),
    var(--app-surface-2);
  box-shadow: inset 3px 0 0 var(--app-accent);
}

.nav-item.active .nav-item__icon {
  color: var(--app-accent);
  background: rgba(124, 108, 255, 0.13);
}

.nav-item__icon {
  display: flex;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  transition: background 150ms ease;
}

.nav-item__icon .q-icon {
  font-size: 18px;
}

.nav-item__label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 500;
  text-overflow: ellipsis;
}

.nav-item__meta {
  color: var(--app-dim);
  font-size: 10px;
  font-weight: 600;
}

.nav-item.active .nav-item__meta {
  color: var(--app-accent);
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid var(--app-border);
}

.privacy-card {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  padding: 10px;
  overflow: hidden;
  border: 1px solid rgba(56, 213, 157, 0.16);
  border-radius: 11px;
  background: linear-gradient(135deg, var(--app-green-soft), transparent 80%);
}

.privacy-card .q-icon {
  margin-top: 1px;
  color: var(--app-green);
  font-size: 16px;
}

.privacy-copy {
  min-width: 0;
  white-space: nowrap;
}

.privacy-title {
  color: var(--app-green);
  font-size: 10.5px;
  font-weight: 700;
}

.privacy-meta {
  margin-top: 2px;
  color: var(--app-muted);
  font-size: 9.5px;
}

.sidebar-settings {
  display: flex;
  align-items: center;
  gap: 4px;
}

.sidebar-settings .q-btn {
  min-width: 34px !important;
  height: 34px;
  border-radius: 9px;
  color: var(--app-muted);
}

.sidebar-settings .q-btn:hover {
  color: var(--app-text);
  background: var(--app-surface-3);
}

.sidebar-collapsed .brand-copy,
.sidebar-collapsed .workspace-copy,
.sidebar-collapsed .sidebar-label,
.sidebar-collapsed .nav-item__label,
.sidebar-collapsed .nav-item__meta,
.sidebar-collapsed .privacy-copy {
  display: none;
}

.sidebar-collapsed .sidebar-inner {
  align-items: center;
  padding-inline: 11px;
}

.sidebar-collapsed .brand,
.sidebar-collapsed .workspace-card,
.sidebar-collapsed .nav-item {
  justify-content: center;
  padding-inline: 0;
}

.sidebar-collapsed .workspace-card {
  width: 44px;
}

.sidebar-collapsed .nav-item {
  width: 44px;
}

.sidebar-collapsed .nav-item.active {
  box-shadow: inset 0 -2px 0 var(--app-accent);
}

.sidebar-collapsed .sidebar-scroll,
.sidebar-collapsed .sidebar-nav {
  align-items: center;
}

.sidebar-collapsed .privacy-card {
  justify-content: center;
  width: 44px;
  padding: 10px 0;
}

.sidebar-collapsed .sidebar-settings {
  flex-direction: column;
}

/* ==========================================================================
   Main / header
   ========================================================================== */
.app-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  height: 100vh;
  overflow: hidden;
}

.app-topbar {
  position: relative;
  z-index: 30;
  display: flex;
  flex: 0 0 var(--app-header-height);
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-height: var(--app-header-height);
  padding: 0 28px;
  border-bottom: 1px solid var(--app-border);
  background: color-mix(in srgb, var(--app-bg) 82%, transparent);
  backdrop-filter: blur(18px);
}

.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.topbar-left {
  gap: 12px;
}

.topbar-title-wrap {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.2;
}

.topbar-kicker {
  color: var(--app-dim);
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}

.topbar-title {
  margin-top: 3px;
  color: var(--app-text);
  font-size: 16px;
  font-weight: 650;
  letter-spacing: -0.02em;
}

.command-trigger {
  display: flex;
  align-items: center;
  gap: 9px;
  width: min(320px, 30vw);
  height: 38px;
  padding: 0 10px 0 12px;
  border: 1px solid var(--app-border);
  border-radius: 11px;
  color: var(--app-muted);
  background: color-mix(in srgb, var(--app-surface) 78%, transparent);
  font-size: 12px;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 150ms ease,
    background 150ms ease,
    box-shadow 150ms ease;
}

.command-trigger:hover {
  border-color: var(--app-border-strong);
  background: var(--app-surface-2);
  box-shadow: var(--app-shadow-soft);
}

.command-trigger .q-icon {
  color: var(--app-dim);
  font-size: 17px;
}

.command-trigger > div {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 20px;
  padding: 0 5px;
  border: 1px solid var(--app-border);
  border-bottom-color: var(--app-border-strong);
  border-radius: 5px;
  color: var(--app-dim);
  background: var(--app-surface-2);
  font-family: var(--app-font);
  font-size: 9.5px;
  font-weight: 600;
  line-height: 1;
}

.topbar-icon {
  min-width: 36px !important;
  height: 36px;
  border: 1px solid transparent;
  border-radius: 9px;
  color: var(--app-muted) !important;
}

.topbar-icon:hover {
  border-color: var(--app-border);
  color: var(--app-text) !important;
  background: var(--app-surface-2);
}

.provider-pill {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  max-width: 240px;
  padding: 0 11px;
  border: 1px solid var(--app-border);
  border-radius: 999px;
  color: var(--app-muted);
  background: color-mix(in srgb, var(--app-surface) 70%, transparent);
  font-size: 10.5px;
  white-space: nowrap;
}

.provider-pill strong {
  max-width: 125px;
  overflow: hidden;
  color: var(--app-text-soft);
  font-weight: 600;
  text-overflow: ellipsis;
}

.status-dot {
  display: inline-block;
  flex: 0 0 7px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--app-green);
  box-shadow: 0 0 0 3px var(--app-green-soft);
}

.status-dot.is-muted {
  background: var(--app-dim);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--app-dim) 12%, transparent);
}

.status-dot.is-warning {
  background: var(--app-amber);
  box-shadow: 0 0 0 3px var(--app-amber-soft);
}

.app-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  scrollbar-gutter: stable;
}

.app-scroll::-webkit-scrollbar,
.sidebar-scroll::-webkit-scrollbar,
.chat-scroll::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

.app-scroll::-webkit-scrollbar-track,
.sidebar-scroll::-webkit-scrollbar-track,
.chat-scroll::-webkit-scrollbar-track {
  background: transparent;
}

.app-scroll::-webkit-scrollbar-thumb,
.sidebar-scroll::-webkit-scrollbar-thumb,
.chat-scroll::-webkit-scrollbar-thumb {
  border: 2px solid transparent;
  border-radius: 10px;
  background: color-mix(in srgb, var(--app-muted) 27%, transparent);
  background-clip: padding-box;
}

.app-scroll::-webkit-scrollbar-thumb:hover,
.sidebar-scroll::-webkit-scrollbar-thumb:hover,
.chat-scroll::-webkit-scrollbar-thumb:hover {
  background: color-mix(in srgb, var(--app-muted) 42%, transparent);
  background-clip: padding-box;
}

.page-wrap {
  width: min(100%, 1480px);
  margin: 0 auto;
  padding: 26px 30px 44px;
  animation: page-in 360ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

@keyframes page-in {
  from {
    opacity: 0;
    transform: translateY(5px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.sr-only-tabs {
  position: absolute !important;
  width: 1px !important;
  height: 1px !important;
  overflow: hidden !important;
  clip: rect(0 0 0 0) !important;
  white-space: nowrap !important;
}

.app-tab-panels,
.app-tab-panels .q-panel,
.app-tab-panels .q-tab-panel {
  padding: 0 !important;
}

.app-tab-panels {
  width: 100%;
}

.app-tab-panels .q-panel,
.app-tab-panels .q-tab-panel,
.app-tab-panels > .q-panel,
.app-tab-panels .nicegui-content {
  width: 100%;
  max-width: none;
}

.app-tab-panels .q-panel {
  display: block;
}

.app-tab-panels .q-tab-panel {
  width: 100%;
  min-height: 100%;
}

.app-tab-panels .q-tab-panel > * {
  width: 100%;
}

/* ==========================================================================
   Page building blocks
   ========================================================================== */
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 24px;
}

.page-heading {
  min-width: 0;
  max-width: 740px;
}

.eyebrow {
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 8px;
  color: var(--app-accent);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.13em;
  text-transform: uppercase;
}

.eyebrow .q-icon {
  font-size: 14px;
}

.page-title {
  margin: 0;
  color: var(--app-text);
  font-size: clamp(23px, 2.1vw, 31px);
  font-weight: 700;
  letter-spacing: -0.035em;
  line-height: 1.15;
}

.page-subtitle {
  max-width: 680px;
  margin-top: 7px;
  color: var(--app-muted);
  font-size: 12.5px;
  line-height: 1.6;
}

.page-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 5px;
}

.surface-card {
  position: relative;
  min-width: 0;
  padding: 18px;
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.025), transparent 42%),
    color-mix(in srgb, var(--app-surface) 94%, transparent);
  box-shadow: 0 1px 0 rgba(255, 255, 255, 0.025) inset;
}

.surface-card--muted {
  background: color-mix(in srgb, var(--app-surface-2) 75%, transparent);
}

.surface-card--accent {
  border-color: rgba(124, 108, 255, 0.25);
  background:
    radial-gradient(circle at 100% 0, rgba(124, 108, 255, 0.14), transparent 40%),
    color-mix(in srgb, var(--app-surface) 94%, transparent);
}

.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
}

.section-title {
  color: var(--app-text);
  font-size: 14px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

.section-copy {
  margin-top: 3px;
  color: var(--app-muted);
  font-size: 11.5px;
  line-height: 1.5;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}

.metric-card {
  position: relative;
  min-width: 0;
  min-height: 122px;
  padding: 15px 16px;
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background: var(--app-surface);
  transition:
    transform 160ms ease,
    border-color 160ms ease,
    box-shadow 160ms ease;
}

.metric-card::after {
  position: absolute;
  right: -34px;
  bottom: -48px;
  width: 110px;
  height: 110px;
  border-radius: 50%;
  background: var(--metric-glow, var(--app-accent-soft));
  content: "";
  filter: blur(6px);
  opacity: 0.7;
}

.metric-card:hover {
  border-color: var(--app-border-strong);
  box-shadow: var(--app-shadow-soft);
  transform: translateY(-1px);
}

.metric-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.metric-label {
  overflow: hidden;
  color: var(--app-muted);
  font-size: 10px;
  font-weight: 650;
  letter-spacing: 0.08em;
  text-overflow: ellipsis;
  text-transform: uppercase;
  white-space: nowrap;
}

.metric-icon {
  display: flex;
  flex: 0 0 28px;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  color: var(--metric-colour, var(--app-accent));
  background: var(--metric-glow, var(--app-accent-soft));
}

.metric-icon .q-icon {
  font-size: 16px;
}

.metric-value {
  position: relative;
  z-index: 1;
  margin-top: 13px;
  overflow: hidden;
  color: var(--app-text);
  font-size: 25px;
  font-weight: 700;
  letter-spacing: -0.04em;
  line-height: 1.05;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.metric-meta {
  position: relative;
  z-index: 1;
  margin-top: 6px;
  overflow: hidden;
  color: var(--app-dim);
  font-size: 10.5px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tone-violet {
  --metric-colour: var(--app-accent);
  --metric-glow: var(--app-accent-soft);
}

.tone-cyan {
  --metric-colour: var(--app-cyan);
  --metric-glow: var(--app-cyan-soft);
}

.tone-green {
  --metric-colour: var(--app-green);
  --metric-glow: var(--app-green-soft);
}

.tone-amber {
  --metric-colour: var(--app-amber);
  --metric-glow: var(--app-amber-soft);
}

.tone-pink {
  --metric-colour: var(--app-pink);
  --metric-glow: var(--app-pink-soft);
}

.split-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(280px, 0.65fr);
  gap: 16px;
}

.stack {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.form-row {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  width: 100%;
}

/* Quasar's uploader defaults to a loud primary header; keep it quiet. */
.dropzone {
  overflow: hidden;
  border: 1px dashed var(--app-border-strong) !important;
  border-radius: 14px !important;
  background: color-mix(in srgb, var(--app-surface-2) 42%, transparent) !important;
  box-shadow: none !important;
  transition: border-color 160ms ease, background 160ms ease;
}

.dropzone:hover {
  border-color: color-mix(in srgb, var(--app-accent) 55%, var(--app-border-strong)) !important;
  background: color-mix(in srgb, var(--app-surface-2) 62%, transparent) !important;
}

/* The header background comes from Quasar's `bg-*` utility (set to
   `transparent` via the uploader's colour prop), so only the divider and
   typography are overridden here. */
.dropzone .q-uploader__header {
  border-bottom: 1px solid var(--app-border);
  color: var(--app-text-soft) !important;
}

.dropzone .q-uploader__header-content {
  padding: 9px 12px;
}

.dropzone .q-uploader__title {
  color: var(--app-text-soft);
  font-size: 12px;
  font-weight: 600;
}

.dropzone .q-uploader__subtitle {
  color: var(--app-muted) !important;
  font-size: 10.5px;
  opacity: 1;
}

.dropzone .q-uploader__header .q-btn {
  color: var(--app-muted) !important;
}

.dropzone .q-uploader__header .q-btn:hover {
  color: var(--app-text) !important;
  background: var(--app-surface-3);
}

.dropzone .q-uploader__list {
  min-height: 74px;
  padding: 10px 12px;
  color: var(--app-muted);
  background: transparent;
}

.dropzone .q-uploader__dnd {
  color: var(--app-dim);
  font-size: 11px;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  width: 100%;
}

.helper-text {
  color: var(--app-dim);
  font-size: 10.5px;
  line-height: 1.55;
}

/* Dynamic Plan/Progress copy rendered through web.formatting.render_reply. */
.panel-markdown {
  overflow-wrap: anywhere;
}

.panel-markdown > :first-child {
  margin-top: 0 !important;
}

.panel-markdown > :last-child {
  margin-bottom: 0 !important;
}

.panel-markdown p {
  margin: 0;
}

.panel-markdown ul,
.panel-markdown ol {
  margin: 0;
  padding-left: 1.2em;
}

.panel-markdown ul {
  list-style: disc;
}

.panel-markdown ol {
  list-style: decimal;
}

.panel-markdown li {
  margin: 1px 0;
}

.panel-markdown li::marker {
  color: var(--app-accent);
  font-weight: 600;
}

.panel-markdown strong {
  color: var(--app-text);
  font-weight: 650;
}

.panel-markdown em {
  color: var(--app-muted);
}

.panel-markdown code {
  padding: 1px 4px;
  border: 1px solid var(--app-border);
  border-radius: 4px;
  color: var(--app-cyan);
  background: var(--app-surface-3);
  font-family: "JetBrains Mono", "Cascadia Code", ui-monospace, monospace;
  font-size: 0.92em;
}

.panel-markdown .math-inline {
  color: var(--app-text);
}

.panel-markdown .math-block {
  display: block;
  margin: 8px 0;
  padding: 8px 10px;
  overflow-x: auto;
  border: 1px solid var(--app-border);
  border-radius: 8px;
  background: var(--app-surface-3);
  text-align: center;
}

.panel-markdown .katex-display {
  margin: 0;
}

.panel-markdown .katex-error {
  color: var(--app-pink);
  font-family: var(--app-font);
  font-size: 0.94em;
}

.chip > .panel-markdown {
  display: inline-block;
  min-width: 0;
}

.session-topic.panel-markdown,
.session-focus.panel-markdown,
.mastery-topic.panel-markdown {
  white-space: normal;
  overflow: visible;
  text-overflow: clip;
}

.hint-line {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--app-muted);
  font-size: 11px;
}

.hint-line .q-icon {
  color: var(--app-accent);
  font-size: 15px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 23px;
  padding: 0 8px;
  border: 1px solid var(--app-border);
  border-radius: 999px;
  color: var(--app-muted);
  background: color-mix(in srgb, var(--app-surface-2) 80%, transparent);
  font-size: 9.5px;
  font-weight: 600;
  white-space: nowrap;
}

.chip .q-icon {
  font-size: 12px;
}

.chip--accent {
  color: var(--app-accent);
  border-color: rgba(124, 108, 255, 0.22);
  background: var(--app-accent-soft);
}

.chip--cyan {
  color: var(--app-cyan);
  border-color: rgba(72, 217, 236, 0.2);
  background: var(--app-cyan-soft);
}

.chip--green {
  color: var(--app-green);
  border-color: rgba(56, 213, 157, 0.2);
  background: var(--app-green-soft);
}

.chip--amber {
  color: var(--app-amber);
  border-color: rgba(245, 184, 75, 0.2);
  background: var(--app-amber-soft);
}

.chip--pink {
  color: var(--app-pink);
  border-color: rgba(251, 113, 133, 0.2);
  background: var(--app-pink-soft);
}

/* ==========================================================================
   Quasar control polish
   ========================================================================== */
.q-btn {
  border-radius: var(--app-radius-sm);
  font-family: var(--app-font);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0;
  text-transform: none;
}

.q-btn .q-icon {
  font-size: 17px;
}

.q-btn--round {
  border-radius: 999px;
}

.q-btn.btn-primary,
.q-btn.btn-secondary,
.q-btn.btn-ghost,
.q-btn.btn-danger {
  min-height: 36px;
  padding: 0 14px;
}

.q-btn.btn-primary {
  color: #fff !important;
  border: 1px solid rgba(144, 133, 255, 0.55);
  background: linear-gradient(135deg, var(--app-accent), #5d91ff) !important;
  box-shadow:
    0 8px 20px rgba(94, 87, 255, 0.25),
    inset 0 1px 0 rgba(255, 255, 255, 0.22);
}

.q-btn.btn-primary:hover {
  background: linear-gradient(135deg, #8b7dff, #6b9cff) !important;
  box-shadow:
    0 10px 26px rgba(94, 87, 255, 0.32),
    inset 0 1px 0 rgba(255, 255, 255, 0.25);
  transform: translateY(-1px);
}

.q-btn.btn-secondary {
  color: var(--app-text-soft) !important;
  border: 1px solid var(--app-border);
  background: var(--app-surface-2) !important;
}

.q-btn.btn-secondary:hover {
  border-color: var(--app-border-strong);
  background: var(--app-surface-3) !important;
}

.q-btn.btn-ghost {
  color: var(--app-muted) !important;
  border: 1px solid transparent;
  background: transparent !important;
}

.q-btn.btn-ghost:hover {
  color: var(--app-text) !important;
  border-color: var(--app-border);
  background: var(--app-surface-2) !important;
}

.q-btn.btn-danger {
  color: var(--app-pink) !important;
  border: 1px solid rgba(251, 113, 133, 0.2);
  background: var(--app-pink-soft) !important;
}

.q-btn:disabled,
.q-btn.disabled {
  opacity: 0.48 !important;
}

.q-field--outlined .q-field__control {
  min-height: 42px;
  border-radius: 11px;
  background: var(--app-input);
}

.q-field--outlined .q-field__control::before {
  border: 1px solid var(--app-border) !important;
}

.q-field--outlined:hover .q-field__control::before {
  border-color: var(--app-border-strong) !important;
}

.q-field--outlined.q-field--focused .q-field__control::after {
  border: 1px solid var(--app-accent) !important;
}

.q-field__native,
.q-field__input,
.q-field__textarea {
  color: var(--app-text) !important;
  font-family: var(--app-font) !important;
  font-size: 12px !important;
}

.q-field__label,
.q-field__bottom {
  color: var(--app-dim) !important;
  font-family: var(--app-font) !important;
  font-size: 11px !important;
}

.q-field--dense .q-field__control {
  min-height: 36px;
}

.q-field--dense .q-field__native,
.q-field--dense .q-field__input {
  font-size: 11.5px !important;
}

.q-placeholder {
  color: var(--app-dim) !important;
  opacity: 1 !important;
}

.q-field__marginal {
  color: var(--app-dim) !important;
}

.q-menu,
.q-dialog .q-card {
  color: var(--app-text);
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background: var(--app-surface);
  box-shadow: var(--app-shadow);
}

.q-item {
  color: var(--app-text-soft);
  border-radius: 8px;
  font-size: 11.5px;
}

.q-item:hover {
  background: var(--app-surface-2);
}

.q-select__dropdown-icon,
.q-checkbox__inner,
.q-radio__inner {
  color: var(--app-dim) !important;
}

.q-checkbox__bg,
.q-radio__bg {
  border-color: var(--app-border-strong) !important;
}

.q-checkbox__inner--truthy,
.q-radio__inner--truthy {
  color: var(--app-accent) !important;
}

.q-toggle__inner--truthy {
  color: var(--app-accent) !important;
}

.q-linear-progress {
  overflow: hidden;
  border-radius: 999px;
  background: var(--app-surface-3) !important;
}

.q-linear-progress__model {
  background: linear-gradient(90deg, var(--app-accent), var(--app-cyan)) !important;
}

.q-circular-progress__track {
  color: var(--app-surface-3) !important;
}

.q-circular-progress__svg {
  color: var(--app-accent);
}

.q-spinner {
  color: var(--app-accent) !important;
}

.q-badge {
  border-radius: 999px;
  font-family: var(--app-font);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.q-separator {
  background: var(--app-border) !important;
}

.q-expansion-item {
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 13px;
  background: var(--app-surface);
}

.q-expansion-item + .q-expansion-item {
  margin-top: 9px;
}

.q-expansion-item__container > .q-item {
  min-height: 50px;
  padding: 0 15px;
}

.q-expansion-item .q-item__label {
  color: var(--app-text-soft);
  font-size: 12px;
  font-weight: 600;
}

.q-expansion-item .q-item__section--avatar {
  min-width: 34px;
  color: var(--app-accent);
}

.q-expansion-item__content {
  padding: 0 15px 15px;
}

.q-notification {
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-surface) !important;
  box-shadow: var(--app-shadow) !important;
  color: var(--app-text) !important;
  font-family: var(--app-font);
  font-size: 12px;
}

.q-notification .q-icon {
  color: var(--app-accent);
}

.q-tooltip {
  border: 1px solid var(--app-border);
  border-radius: 7px;
  background: var(--app-surface-3);
  color: var(--app-text-soft);
  font-family: var(--app-font);
  font-size: 10px;
}

/* ==========================================================================
   Tables
   ========================================================================== */
.table-shell {
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 13px;
  background: var(--app-surface);
}

.data-table {
  width: 100%;
  border: 0 !important;
  background: transparent !important;
  box-shadow: none !important;
}

.data-table .q-table__top,
.data-table .q-table__bottom {
  padding: 9px 14px;
  border-color: var(--app-border);
  color: var(--app-dim);
  background: transparent;
  font-size: 10.5px;
}

.data-table thead tr {
  background: color-mix(in srgb, var(--app-surface-2) 85%, transparent);
}

.data-table thead th {
  height: 37px !important;
  padding: 0 14px !important;
  border-color: var(--app-border) !important;
  color: var(--app-dim);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.075em;
  text-transform: uppercase;
}

.data-table tbody td {
  height: 43px !important;
  padding: 0 14px !important;
  border-color: color-mix(in srgb, var(--app-border) 70%, transparent) !important;
  color: var(--app-text-soft);
  font-size: 11px;
}

.data-table tbody tr:hover td {
  background: var(--app-surface-2) !important;
}

.data-table .q-table__bottom .q-btn {
  min-width: 28px !important;
  min-height: 28px;
  color: var(--app-muted);
}

/* ==========================================================================
   Empty states
   ========================================================================== */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 220px;
  padding: 32px 22px;
  text-align: center;
}

.empty-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  margin-bottom: 13px;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  color: var(--app-accent);
  background:
    radial-gradient(circle at 30% 20%, rgba(255, 255, 255, 0.1), transparent 50%),
    var(--app-accent-soft);
}

.empty-icon .q-icon {
  font-size: 22px;
}

.empty-title {
  color: var(--app-text);
  font-size: 14px;
  font-weight: 650;
  letter-spacing: -0.015em;
}

.empty-copy {
  max-width: 360px;
  margin-top: 5px;
  color: var(--app-muted);
  font-size: 11px;
  line-height: 1.6;
}

.empty-action {
  margin-top: 14px;
}

/* ==========================================================================
   Chat
   ========================================================================== */
.chat-page {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: calc(100vh - var(--app-header-height) - 50px);
  min-height: 600px;
}

.chat-surface {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 18px;
  background:
    radial-gradient(circle at 82% -20%, rgba(124, 108, 255, 0.09), transparent 42%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.012), transparent 24%),
    var(--app-surface);
  box-shadow: var(--app-shadow-soft);
}

.chat-toolbar {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  min-height: 52px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--app-border);
  background: color-mix(in srgb, var(--app-surface) 84%, transparent);
  backdrop-filter: blur(12px);
}

.chat-toolbar__left,
.chat-toolbar__right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.chat-title {
  color: var(--app-text-soft);
  font-size: 12px;
  font-weight: 600;
}

.chat-toolbar .chip {
  min-height: 22px;
}

.chat-scroll {
  flex: 1;
  min-height: 0;
}

.chat-scroll .q-scrollarea__container {
  height: 100%;
}

.chat-scroll .q-scrollarea__content {
  width: 100%;
  min-height: 100%;
}

.chat-list {
  display: flex;
  flex-direction: column;
  gap: 18px;
  width: min(100%, 880px);
  min-height: 100%;
  margin: 0 auto;
  padding: 24px 24px 18px;
}

.chat-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 100%;
  padding: 22px 12px 34px;
  text-align: center;
  animation: chat-empty-in 500ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

@keyframes chat-empty-in {
  from {
    opacity: 0;
    transform: translateY(8px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.chat-empty-mark {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 54px;
  height: 54px;
  margin-bottom: 18px;
  border: 1px solid rgba(124, 108, 255, 0.28);
  border-radius: 17px;
  color: #fff;
  background:
    radial-gradient(circle at 32% 20%, rgba(255, 255, 255, 0.34), transparent 44%),
    linear-gradient(135deg, #7c6cff, #4d9fff 58%, #3edbc4);
  box-shadow:
    0 15px 38px rgba(94, 87, 255, 0.26),
    inset 0 1px 0 rgba(255, 255, 255, 0.28);
}

.chat-empty-mark::after {
  position: absolute;
  inset: -12px;
  z-index: -1;
  border-radius: 28px;
  background: radial-gradient(circle, rgba(124, 108, 255, 0.24), transparent 68%);
  content: "";
  filter: blur(10px);
}

.chat-empty-mark .q-icon {
  font-size: 27px;
}

.chat-empty-title {
  margin: 0;
  color: var(--app-text);
  font-size: clamp(24px, 2.8vw, 36px);
  font-weight: 720;
  letter-spacing: -0.045em;
  line-height: 1.14;
}

.chat-empty-title span {
  color: transparent;
  background: linear-gradient(100deg, var(--app-accent), #79a8ff 55%, var(--app-cyan));
  background-clip: text;
  -webkit-background-clip: text;
}

.chat-empty-copy {
  max-width: 510px;
  margin-top: 9px;
  color: var(--app-muted);
  font-size: 12px;
  line-height: 1.65;
}

.suggestion-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px;
  width: min(100%, 610px);
  margin-top: 22px;
  text-align: left;
}

.suggestion-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-height: 66px;
  padding: 11px 12px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  color: var(--app-text-soft);
  background: color-mix(in srgb, var(--app-surface-2) 64%, transparent);
  text-align: left;
  cursor: pointer;
  transition:
    transform 160ms ease,
    border-color 160ms ease,
    background 160ms ease,
    box-shadow 160ms ease;
}

.suggestion-card:hover {
  border-color: rgba(124, 108, 255, 0.3);
  background: var(--app-surface-2);
  box-shadow: 0 9px 26px rgba(0, 0, 0, 0.14);
  transform: translateY(-2px);
}

.suggestion-icon {
  display: flex;
  flex: 0 0 29px;
  align-items: center;
  justify-content: center;
  width: 29px;
  height: 29px;
  border-radius: 8px;
  color: var(--app-accent);
  background: var(--app-accent-soft);
}

.suggestion-icon .q-icon {
  font-size: 15px;
}

.suggestion-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 2px;
}

.suggestion-title {
  color: var(--app-text-soft);
  font-size: 11px;
  font-weight: 620;
  line-height: 1.35;
}

.suggestion-meta {
  overflow: hidden;
  color: var(--app-dim);
  font-size: 9.5px;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.message {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  animation: message-in 280ms cubic-bezier(0.22, 1, 0.36, 1) both;
}

@keyframes message-in {
  from {
    opacity: 0;
    transform: translateY(4px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.message--user {
  justify-content: flex-end;
  padding-left: 13%;
}

.message--assistant {
  padding-right: 4%;
}

.message-avatar {
  display: flex;
  flex: 0 0 29px;
  align-items: center;
  justify-content: center;
  width: 29px;
  height: 29px;
  margin-top: 2px;
  border: 1px solid rgba(124, 108, 255, 0.26);
  border-radius: 9px;
  color: #fff;
  background: linear-gradient(135deg, #7c6cff, #4d9fff 62%, #42d9c7);
  box-shadow: 0 5px 14px rgba(94, 87, 255, 0.18);
}

.message-avatar .q-icon {
  font-size: 15px;
}

.message-body {
  display: flex;
  flex-direction: column;
  min-width: 0;
  max-width: 100%;
  gap: 5px;
}

.message--user .message-body {
  align-items: flex-end;
}

.message-name {
  padding-left: 2px;
  color: var(--app-dim);
  font-size: 9.5px;
  font-weight: 650;
  letter-spacing: 0.03em;
}

.message-meta {
  display: flex;
  align-items: center;
  gap: 4px;
}

.message-copy {
  min-height: 16px !important;
  min-width: 16px !important;
  padding: 0 !important;
  color: var(--app-dim) !important;
  opacity: 0;
  transition:
    opacity 140ms ease,
    color 140ms ease;
}

.message-body:hover .message-copy,
.message-copy:focus-visible {
  opacity: 1;
}

.message-copy:hover {
  color: var(--app-accent) !important;
}

.message-bubble {
  min-width: 0;
  padding: 11px 14px;
  border: 1px solid var(--app-border);
  border-radius: 4px 14px 14px 14px;
  background: var(--app-surface-2);
}

.message--user .message-bubble {
  border-color: rgba(124, 108, 255, 0.28);
  border-radius: 14px 4px 14px 14px;
  background:
    linear-gradient(135deg, rgba(124, 108, 255, 0.23), rgba(79, 147, 255, 0.11)),
    var(--app-surface-2);
}

.message-markdown {
  color: var(--app-text-soft);
  font-size: 12.5px;
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.message-markdown > :first-child {
  margin-top: 0 !important;
}

.message-markdown > :last-child {
  margin-bottom: 0 !important;
}

.message-markdown p {
  margin: 0 0 10px;
}

.message-markdown h1,
.message-markdown h2,
.message-markdown h3,
.message-markdown h4 {
  margin: 16px 0 8px;
  color: var(--app-text);
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.35;
}

.message-markdown h1 {
  font-size: 17px;
}

.message-markdown h2 {
  font-size: 15px;
}

.message-markdown h3 {
  font-size: 13.5px;
}

.message-markdown h4 {
  font-size: 12.5px;
}

.message-markdown ul,
.message-markdown ol {
  margin: 8px 0 10px;
  padding-left: 20px;
}

/* Tailwind resets list markers, so bring them back for replies. */
.message-markdown ul {
  list-style: disc;
}

.message-markdown ol {
  list-style: decimal;
}

.message-markdown li {
  margin: 4px 0;
}

.message-markdown li::marker {
  color: var(--app-accent);
  font-weight: 600;
}

.message-markdown li > p {
  margin: 0 0 4px;
}

.message-markdown li > ul,
.message-markdown li > ol {
  margin: 4px 0 2px;
}

.message-markdown strong {
  color: var(--app-text);
  font-weight: 650;
}

.message-markdown em {
  color: var(--app-text-soft);
}

.message-markdown a {
  color: var(--app-cyan);
  text-decoration: none;
}

.message-markdown a:hover {
  text-decoration: underline;
}

.message-markdown code {
  padding: 1px 5px;
  border: 1px solid var(--app-border);
  border-radius: 5px;
  color: var(--app-cyan);
  background: var(--app-surface-3);
  font-family: "JetBrains Mono", "Cascadia Code", ui-monospace, monospace;
  font-size: 11px;
}

.message-markdown pre {
  margin: 11px 0;
  padding: 11px 13px;
  overflow-x: auto;
  border: 1px solid var(--app-border);
  border-radius: 9px;
  background: var(--app-bg-soft);
}

.message-markdown pre code {
  padding: 0;
  border: 0;
  color: var(--app-text-soft);
  background: transparent;
  font-size: 11px;
  line-height: 1.65;
}

.message-markdown .codehilite {
  margin: 11px 0;
  border: 1px solid var(--app-border);
  border-radius: 9px;
  background: var(--app-bg-soft);
}

.message-markdown .codehilite pre {
  margin: 0;
  border: 0;
  background: transparent;
}

.message-markdown blockquote {
  margin: 11px 0;
  padding: 8px 12px;
  border-left: 2px solid var(--app-accent);
  border-radius: 0 7px 7px 0;
  color: var(--app-muted);
  background: var(--app-accent-soft);
}

.message-markdown blockquote p:last-child {
  margin-bottom: 0;
}

.message-markdown table {
  width: 100%;
  margin: 11px 0;
  border-collapse: collapse;
  font-size: 11.5px;
}

.message-markdown th,
.message-markdown td {
  padding: 7px 9px;
  border: 1px solid var(--app-border);
  text-align: left;
}

.message-markdown th {
  color: var(--app-text);
  background: var(--app-surface-3);
  font-weight: 620;
}

.message-markdown tbody tr:nth-child(even) {
  background: color-mix(in srgb, var(--app-surface-3) 45%, transparent);
}

.message-markdown hr {
  margin: 14px 0;
  border: 0;
  border-top: 1px solid var(--app-border);
}

/* Equations typeset by KaTeX (see web/static/math.js). */
.message-markdown .math-inline {
  color: var(--app-text);
}

.message-markdown .math-block {
  display: block;
  margin: 12px 0;
  padding: 12px 14px;
  overflow-x: auto;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-surface-3);
  text-align: center;
}

.message-markdown .katex {
  font-size: 1.06em;
}

.message-markdown .katex-display {
  margin: 0;
}

.message-markdown .katex-error {
  color: var(--app-pink);
  font-family: var(--app-font);
  font-size: 0.94em;
}

.message-tools {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  margin-top: 3px;
}

.message-tools .q-expansion-item {
  border-radius: 9px;
  background: color-mix(in srgb, var(--app-surface-2) 65%, transparent);
}

.message-tools .q-expansion-item__container > .q-item {
  min-height: 34px;
  padding: 0 10px;
}

.message-tools .q-item__label {
  color: var(--app-muted);
  font-size: 10.5px;
  font-weight: 500;
}

.message-tools .q-item__section--avatar {
  min-width: 25px;
}

.message-tools .q-item__section--avatar .q-icon {
  font-size: 13px;
}

.message-tools .q-expansion-item__content {
  padding: 0 10px 10px;
}

.message-note {
  padding-left: 2px;
  color: var(--app-dim);
  font-size: 10px;
}

.message-note.is-warning {
  color: var(--app-amber);
}

.message-note.is-error {
  color: var(--app-pink);
}

/* Generated graphs (plotter tool): shown directly in the chat flow. */
.graph-img {
  display: block;
  width: min(100%, 880px);
  max-height: 460px;
  margin: 12px auto 6px;
  border: 1px solid var(--app-border-strong);
  border-radius: 11px;
  box-shadow: 0 8px 22px rgba(0, 0, 0, 0.16);
  object-fit: contain;
}

.graph-dialog > .q-card__inner {
  max-width: min(92vw, 900px);
  max-height: min(92vh, 85vh);
  overflow: auto;
}

.graph-dialog__title {
  margin-bottom: 10px;
  color: var(--app-text);
  font-size: 13px;
  font-weight: 650;
}

/* Documents produced by doc_tool: HTML source plus Word/PDF exports. */
.doc-links {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
}

.doc-links__icon {
  color: var(--app-dim);
  font-size: 14px;
}

.doc-link {
  padding: 3px 9px;
  border: 1px solid var(--app-border);
  border-radius: 7px;
  color: var(--app-cyan);
  background: var(--app-surface-3);
  font-size: 10px;
  font-weight: 620;
  letter-spacing: 0.03em;
  text-decoration: none;
}

.doc-link:hover {
  border-color: color-mix(in srgb, var(--app-cyan) 45%, var(--app-border));
  text-decoration: none;
}

.thinking-line {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--app-muted);
  font-size: 11px;
}

.thinking-dots {
  display: inline-flex;
  gap: 3px;
}

.thinking-dots i {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: var(--app-accent);
  animation: thinking 1.1s ease-in-out infinite;
}

.thinking-dots i:nth-child(2) {
  animation-delay: 0.14s;
}

.thinking-dots i:nth-child(3) {
  animation-delay: 0.28s;
}

@keyframes thinking {
  0%,
  70%,
  100% {
    opacity: 0.28;
    transform: translateY(0);
  }
  35% {
    opacity: 1;
    transform: translateY(-3px);
  }
}

.composer-wrap {
  flex: 0 0 auto;
  padding: 10px 16px 14px;
  border-top: 1px solid var(--app-border);
  background: color-mix(in srgb, var(--app-surface) 90%, transparent);
  backdrop-filter: blur(15px);
}

.composer-shell {
  width: min(100%, 880px);
  margin: 0 auto;
  padding: 9px 10px 8px;
  border: 1px solid var(--app-border-strong);
  border-radius: 15px;
  background: var(--app-surface-2);
  box-shadow:
    0 10px 30px rgba(0, 0, 0, 0.13),
    inset 0 1px 0 rgba(255, 255, 255, 0.035);
  transition:
    border-color 150ms ease,
    box-shadow 150ms ease;
}

.composer-shell:focus-within {
  border-color: rgba(124, 108, 255, 0.55);
  box-shadow:
    0 12px 34px rgba(94, 87, 255, 0.13),
    0 0 0 3px rgba(124, 108, 255, 0.08);
}

.composer-input .q-field__control {
  min-height: 38px !important;
  padding: 0 4px !important;
  background: transparent !important;
}

.composer-input .q-field__control::before,
.composer-input .q-field__control::after {
  display: none !important;
}

.composer-input .q-field__native,
.composer-input .q-field__textarea {
  color: var(--app-text) !important;
  font-size: 12.5px !important;
  line-height: 1.55 !important;
}

.composer-input .q-field__native {
  max-height: 170px;
  overflow-y: auto;
}

.composer-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 32px;
  padding: 3px 1px 0;
}

.composer-left,
.composer-right {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.composer-tool {
  min-width: 29px !important;
  height: 29px;
  border-radius: 7px;
  color: var(--app-dim) !important;
}

.composer-tool:hover {
  color: var(--app-text) !important;
  background: var(--app-surface-3) !important;
}

.composer-mode {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 25px;
  padding: 0 8px;
  border: 1px solid var(--app-border);
  border-radius: 7px;
  color: var(--app-muted);
  background: var(--app-surface);
  font-size: 9.5px;
  font-weight: 600;
}

.composer-mode .q-icon {
  color: var(--app-accent);
  font-size: 12px;
}

.composer-hint {
  padding: 0 7px;
  color: var(--app-dim);
  font-size: 9.5px;
}

.send-button {
  min-width: 34px !important;
  width: 34px;
  height: 34px;
  border-radius: 9px !important;
  color: #fff !important;
  background: linear-gradient(135deg, var(--app-accent), #5d91ff) !important;
  box-shadow: 0 5px 16px rgba(94, 87, 255, 0.24);
}

.send-button:hover {
  background: linear-gradient(135deg, #8b7dff, #6b9cff) !important;
  transform: translateY(-1px);
}

.send-button.q-btn--disabled {
  color: var(--app-dim) !important;
  background: var(--app-surface-3) !important;
  box-shadow: none;
}

.composer-status {
  width: min(100%, 880px);
  min-height: 15px;
  margin: 5px auto 0;
  padding: 0 5px;
  color: var(--app-dim);
  font-size: 9.5px;
}

.mode-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
}

.mode-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 27px;
  padding: 0 9px;
  border: 1px solid transparent;
  border-radius: 7px;
  color: var(--app-muted);
  background: transparent;
  font-size: 10px;
  font-weight: 600;
  cursor: pointer;
  transition: all 140ms ease;
}

.mode-chip:hover {
  color: var(--app-text-soft);
  background: var(--app-surface-2);
}

.mode-chip.active {
  color: var(--app-accent);
  border-color: rgba(124, 108, 255, 0.23);
  background: var(--app-accent-soft);
}

.mode-chip .q-icon {
  font-size: 13px;
}

/* ==========================================================================
   Command palette
   ========================================================================== */
.command-dialog .q-dialog__inner {
  padding: 16px;
}

.command-card {
  width: min(620px, calc(100vw - 32px));
  max-width: 620px !important;
  align-items: stretch;
  padding: 0 !important;
  overflow: hidden;
  border: 1px solid var(--app-border-strong) !important;
  border-radius: 16px !important;
  background: var(--app-surface) !important;
  box-shadow: var(--app-shadow) !important;
}

.command-head {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 13px 15px;
  border-bottom: 1px solid var(--app-border);
}

.command-head .q-icon {
  color: var(--app-muted);
  font-size: 18px;
}

.command-search {
  flex: 1;
  min-width: 0;
}

.command-search .q-field__control {
  min-height: 30px !important;
  background: transparent !important;
}

.command-search .q-field__control::before,
.command-search .q-field__control::after {
  display: none !important;
}

.command-body {
  max-height: min(52vh, 430px);
  overflow-y: auto;
  padding: 9px;
}

.command-group-label {
  padding: 8px 9px 5px;
  color: var(--app-dim);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.command-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 39px;
  padding: 0 9px;
  border: 1px solid transparent;
  border-radius: 9px;
  color: var(--app-text-soft);
  background: transparent;
  font-size: 11.5px;
  text-align: left;
  cursor: pointer;
}

.command-item:hover {
  border-color: var(--app-border);
  background: var(--app-surface-2);
}

.command-item__icon {
  display: flex;
  flex: 0 0 25px;
  align-items: center;
  justify-content: center;
  width: 25px;
  height: 25px;
  border-radius: 7px;
  color: var(--app-accent);
  background: var(--app-accent-soft);
}

.command-item__icon .q-icon {
  font-size: 14px;
}

.command-item__label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.command-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 9px 15px;
  border-top: 1px solid var(--app-border);
  color: var(--app-dim);
  background: var(--app-surface-2);
  font-size: 9.5px;
}

.command-footer span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

/* ==========================================================================
   Quiz
   ========================================================================== */
.quiz-shell {
  width: min(100%, 900px);
  margin: 0 auto;
}

.quiz-stage {
  min-height: 340px;
}

.quiz-topline {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 16px;
}

.quiz-progress-wrap {
  flex: 1;
  min-width: 120px;
}

.quiz-progress-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 6px;
  color: var(--app-muted);
  font-size: 10px;
}

.quiz-question {
  max-width: 780px;
  color: var(--app-text);
  font-size: 18px;
  font-weight: 620;
  letter-spacing: -0.022em;
  line-height: 1.45;
}

.quiz-choices {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
  margin-top: 18px;
}

.quiz-choices .q-radio {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: color-mix(in srgb, var(--app-surface-2) 48%, transparent);
  transition:
    border-color 150ms ease,
    background 150ms ease;
}

.quiz-choices .q-radio:hover {
  border-color: var(--app-border-strong);
  background: var(--app-surface-2);
}

.quiz-choices .q-radio__label {
  width: 100%;
  color: var(--app-text-soft);
  font-size: 11.5px;
  line-height: 1.5;
}

.quiz-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
}

.feedback-card {
  margin-top: 14px;
  padding: 13px 15px;
  border: 1px solid var(--app-border);
  border-radius: 11px;
  background: var(--app-surface-2);
  color: var(--app-text-soft);
  font-size: 11.5px;
  line-height: 1.65;
}

.feedback-card.is-correct {
  border-color: rgba(56, 213, 157, 0.28);
  background: linear-gradient(135deg, var(--app-green-soft), transparent);
}

.feedback-card.is-wrong {
  border-color: rgba(251, 113, 133, 0.26);
  background: linear-gradient(135deg, var(--app-pink-soft), transparent);
}

.feedback-card p {
  margin: 0 0 6px;
}

.feedback-card p:last-child {
  margin-bottom: 0;
}

.quiz-feedback ul,
.quiz-feedback ol {
  margin: 6px 0;
  padding-left: 18px;
}

.quiz-feedback ul {
  list-style: disc;
}

.quiz-feedback ol {
  list-style: decimal;
}

.quiz-feedback li {
  margin: 3px 0;
}

.quiz-feedback li::marker {
  color: var(--app-accent);
}

.quiz-feedback code {
  padding: 1px 4px;
  border: 1px solid var(--app-border);
  border-radius: 4px;
  color: var(--app-cyan);
  background: var(--app-surface-3);
  font-family: "JetBrains Mono", "Cascadia Code", ui-monospace, monospace;
  font-size: 10.5px;
}

.quiz-feedback .math-block {
  display: block;
  margin: 9px 0;
  padding: 10px 12px;
  overflow-x: auto;
  border: 1px solid var(--app-border);
  border-radius: 9px;
  background: var(--app-surface-3);
  text-align: center;
}

/* ==========================================================================
   Plan timeline
   ========================================================================== */
.timeline {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.timeline-week {
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 13px;
  background: var(--app-surface);
}

.timeline-week-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--app-border);
  background: color-mix(in srgb, var(--app-surface-2) 78%, transparent);
}

.timeline-week-title {
  display: flex;
  align-items: center;
  gap: 9px;
  color: var(--app-text-soft);
  font-size: 11.5px;
  font-weight: 650;
}

.week-marker {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 25px;
  height: 25px;
  border-radius: 7px;
  color: var(--app-accent);
  background: var(--app-accent-soft);
  font-size: 9px;
  font-weight: 700;
}

.session-row {
  display: grid;
  grid-template-columns: 54px minmax(0, 1.25fr) minmax(150px, 0.8fr) 100px;
  align-items: center;
  gap: 12px;
  min-height: 48px;
  padding: 7px 14px;
  border-bottom: 1px solid color-mix(in srgb, var(--app-border) 65%, transparent);
}

.session-row:last-child {
  border-bottom: 0;
}

.session-day {
  color: var(--app-dim);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.session-topic {
  overflow: hidden;
  color: var(--app-text-soft);
  font-size: 11.5px;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-focus {
  overflow: hidden;
  color: var(--app-muted);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-due {
  color: var(--app-dim);
  font-size: 10px;
  text-align: right;
}

/* ==========================================================================
   Progress
   ========================================================================== */
.mastery-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.mastery-card {
  min-width: 0;
  padding: 13px 14px;
  border: 1px solid var(--app-border);
  border-radius: 12px;
  background: var(--app-surface);
  transition:
    border-color 150ms ease,
    transform 150ms ease;
}

.mastery-card:hover {
  border-color: var(--app-border-strong);
  transform: translateY(-1px);
}

.mastery-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.mastery-topic {
  overflow: hidden;
  color: var(--app-text-soft);
  font-size: 11.5px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mastery-pct {
  color: var(--app-accent);
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.03em;
}

.mastery-meta {
  margin-top: 6px;
  color: var(--app-dim);
  font-size: 9.5px;
}

.weak-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

/* ==========================================================================
   Responsive
   ========================================================================== */
@media (max-width: 1180px) {
  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .split-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .provider-pill strong {
    max-width: 88px;
  }
}

@media (max-width: 980px) {
  /* Keep the standard sidebar width so the footer privacy card can show
     its text; the nav items above stay icon-only either way. */
  .app-root,
  .app-root.sidebar-collapsed {
    grid-template-columns: var(--app-sidebar-width) minmax(0, 1fr);
  }

  .app-sidebar .brand-copy,
  .app-sidebar .workspace-copy,
  .app-sidebar .sidebar-label,
  .app-sidebar .nav-item__label,
  .app-sidebar .nav-item__meta {
    display: none;
  }

  .app-sidebar .privacy-copy {
    display: flex;
    white-space: normal;
  }

  .app-sidebar .privacy-card {
    justify-content: center;
  }

  .app-sidebar .sidebar-inner {
    align-items: center;
    padding-inline: 11px;
  }

  .app-sidebar .brand,
  .app-sidebar .workspace-card,
  .app-sidebar .nav-item {
    justify-content: center;
    padding-inline: 0;
  }

  .app-sidebar .workspace-card,
  .app-sidebar .nav-item {
    width: 44px;
  }

  .app-sidebar .nav-item.active {
    box-shadow: inset 0 -2px 0 var(--app-accent);
  }

  .app-sidebar .sidebar-settings {
    flex-direction: column;
  }

  .app-topbar {
    padding-inline: 20px;
  }

  .page-wrap {
    padding-inline: 20px;
  }
}

@media (max-width: 760px) {
  .app-root,
  .app-root.sidebar-collapsed {
    grid-template-columns: minmax(0, 1fr);
  }

  .app-sidebar {
    position: fixed;
    top: 0;
    left: 0;
    width: min(280px, 84vw);
    transform: translateX(-102%);
    visibility: hidden;
    pointer-events: none;
    box-shadow: var(--app-shadow);
  }

  .app-sidebar .brand-copy,
  .app-sidebar .workspace-copy,
  .app-sidebar .sidebar-label,
  .app-sidebar .nav-item__label,
  .app-sidebar .nav-item__meta {
    display: flex;
  }

  .app-sidebar .sidebar-label {
    display: block;
  }

  .app-sidebar .privacy-copy {
    display: block;
  }

  .app-sidebar .sidebar-inner {
    align-items: stretch;
    padding: 18px 14px 14px;
  }

  .app-sidebar .brand,
  .app-sidebar .workspace-card,
  .app-sidebar .nav-item {
    justify-content: flex-start;
    width: 100%;
  }

  .app-sidebar .workspace-card {
    padding-inline: 10px;
  }

  .app-sidebar .nav-item {
    padding-inline: 10px;
  }

  .app-sidebar .nav-item.active {
    box-shadow: inset 3px 0 0 var(--app-accent);
  }

  .app-sidebar .sidebar-settings {
    flex-direction: row;
  }

  body.mobile-sidebar-open .app-sidebar {
    transform: translateX(0);
    visibility: visible;
    pointer-events: auto;
  }

  body.mobile-sidebar-open::after {
    position: fixed;
    inset: 0;
    z-index: 35;
    background: rgba(0, 0, 0, 0.52);
    content: "";
    backdrop-filter: blur(3px);
  }

  .topbar-kicker,
  .provider-pill {
    display: none;
  }

  .command-trigger {
    width: 38px;
    padding: 0;
    justify-content: center;
    border-color: transparent;
    background: transparent;
  }

  .command-trigger span,
  .command-trigger > div,
  .command-trigger kbd {
    display: none;
  }

  .topbar-left {
    flex: 1;
  }

  .topbar-title-wrap {
    min-width: 0;
  }

  .topbar-title {
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }

  .app-topbar {
    padding-inline: 13px;
  }

  .page-wrap {
    padding: 20px 14px 32px;
  }

  .page-header {
    flex-direction: column;
    gap: 12px;
  }

  .page-actions {
    width: 100%;
    justify-content: flex-start;
  }

  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .form-row {
    flex-direction: column;
    align-items: stretch;
  }

  .form-row > * {
    width: 100% !important;
  }

  .field-grid,
  .mastery-grid,
  .suggestion-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .session-row {
    grid-template-columns: 45px minmax(0, 1fr) 84px;
  }

  .session-focus {
    display: none;
  }

  .chat-page {
    height: calc(100vh - var(--app-header-height) - 32px);
    min-height: 540px;
  }

  .chat-list {
    padding-inline: 14px;
  }

  .chat-toolbar {
    padding-inline: 11px;
  }

  .chat-toolbar .chip {
    display: none;
  }

  .composer-wrap {
    padding-inline: 9px;
  }

  .composer-hint {
    display: none;
  }

  .message--user {
    padding-left: 5%;
  }

  .message--assistant {
    padding-right: 0;
  }
}

@media (max-width: 500px) {
  .metric-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .page-title {
    font-size: 23px;
  }

  .chat-empty-title {
    font-size: 25px;
  }

  .chat-empty {
    padding-top: 16px;
  }

  .mode-chip span {
    display: none;
  }

  .mode-chip {
    width: 28px;
    padding: 0;
    justify-content: center;
  }
}

/* ==========================================================================
   Motion / accessibility
   ========================================================================== */
.skip-link {
  position: fixed;
  top: 8px;
  left: 8px;
  z-index: 1000;
  padding: 8px 12px;
  border: 1px solid var(--app-border-strong);
  border-radius: 8px;
  color: #fff;
  background: var(--app-accent);
  font-size: 11px;
  transform: translateY(-160%);
  transition: transform 120ms ease;
}

.skip-link:focus {
  transform: translateY(0);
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
