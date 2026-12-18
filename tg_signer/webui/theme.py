# Added for tg-signer-panel on 2026-12-17.
# See THIRD_PARTY_NOTICES.md for licensing and upstream attribution.
"""Shared, responsive styling for the local task console."""

from nicegui import ui


def apply_theme() -> None:
    ui.colors(
        primary="#4f46e5",
        secondary="#6366f1",
        accent="#a96508",
        positive="#15803d",
        negative="#c93434",
        warning="#a96508",
        info="#2563eb",
        dark="#20243a",
    )
    ui.add_css(
        r"""
        :root {
            --console-ink: #20243a;
            --console-muted: #778095;
            --console-line: #e8eaf2;
            --console-canvas: #f6f7fb;
            --console-surface: #ffffff;
            --console-primary: #4f46e5;
            --console-primary-soft: #eeedff;
        }
        html, body, #q-app { min-width: 0; min-height: 100%; }
        html, body { margin: 0; background: var(--console-canvas); }
        body, .q-field, .q-btn, .q-tab, .q-menu, .q-dialog {
            font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI",
                "Microsoft YaHei", "PingFang SC", sans-serif;
            font-size: 14px;
            letter-spacing: 0;
        }
        body { color: var(--console-ink); line-height: 1.55; }
        *, *::before, *::after { box-sizing: border-box; }
        .nicegui-content { padding: 0; gap: 0; }
        .app-shell {
            width: 100%; min-width: 0; min-height: 100dvh;
            margin: 0 auto; padding: 0; gap: 0;
        }
        .app-shell > *, .q-tab-panel > *, .q-panel, .q-tab-panels {
            min-width: 0; max-width: 100%;
        }
        .app-header {
            width: 100%; display: flex; align-items: center;
            justify-content: space-between; flex-wrap: wrap;
            gap: 16px; min-height: 88px; padding: 18px 32px;
            border-bottom: 1px solid var(--console-line); background: #fff;
        }
        .app-header .text-2xl { font-size: 23px; line-height: 1.3; }
        .app-mark {
            width: 40px; height: 40px; flex: 0 0 40px;
            display: flex; align-items: center; justify-content: center;
            border-radius: 12px; background: var(--console-primary);
            color: #fff; box-shadow: 0 4px 12px #4f46e526;
        }
        .app-title { font-size: 20px; font-weight: 700; line-height: 1.4; letter-spacing: -.5px; }
        .app-subtitle { margin-top: 3px; font-size: 12px; color: var(--console-muted); }
        .app-header-status { border: 1px solid var(--console-line); border-radius: 8px; padding: 7px 12px; }
        .app-workspace {
            display: grid; grid-template-columns: 212px minmax(0, 1fr);
            width: 100%; min-width: 0; min-height: calc(100dvh - 88px);
            background: var(--console-canvas);
        }
        .app-nav {
            width: 100%; background: var(--console-surface);
        }
        .app-sidebar-frame { min-width: 0; align-self: stretch; background: #fff; border-right: 1px solid var(--console-line); }
        .app-sidebar {
            display: flex; height: 100%; align-self: stretch; padding: 28px 14px;
        }
        .mobile-menu-toggle.q-btn { display: none; }
        .app-sidebar .q-tabs__content { width: 100%; padding: 0; gap: 7px; }
        .app-sidebar .q-tab {
            width: 100%; min-height: 46px; flex: 0 0 auto;
            justify-content: flex-start; padding: 0 17px; border-radius: 9px;
        }
        .app-sidebar .q-tab__content {
            width: 100%; justify-content: flex-start; gap: 11px;
        }
        .app-sidebar .q-tab__icon { margin: 0; font-size: 20px; }
        .app-sidebar .q-tab--inactive:hover { background: #f5f6fb; }
        .app-sidebar .q-tab--active { color: var(--console-primary); background: var(--console-primary-soft); }
        .app-sidebar .q-tab--active .q-tab__label { font-weight: 650; }
        .app-sidebar .q-tab__indicator {
            display: none;
        }
        .app-mobile-nav {
            display: flex; width: 100%; min-width: 0; min-height: 0;
            flex: 1 1 auto; padding: 12px 0; overflow-y: auto;
        }
        .app-mobile-nav .q-tabs__content {
            width: 100%; min-width: 0; padding: 0; gap: 0;
            justify-content: flex-start;
        }
        .app-mobile-nav .q-tab {
            width: 100%; min-height: 48px; flex: 0 0 auto;
            justify-content: flex-start; padding: 0 20px; border-radius: 0;
        }
        .app-mobile-nav .q-tab__content {
            width: 100%; justify-content: flex-start; gap: 11px;
        }
        .app-mobile-nav .q-tab__icon { margin: 0; font-size: 20px; }
        .app-mobile-nav .q-tab--inactive:hover { background: #f5f7fa; }
        .app-mobile-nav .q-tab--active { color: var(--console-primary); background: var(--console-primary-soft); }
        .app-mobile-nav .q-tab__indicator {
            top: 0; right: 0; bottom: 0; left: auto;
            width: 3px; height: auto; background: var(--console-primary);
        }
        .app-main {
            width: 100%; min-width: 0; overflow: hidden;
            background: var(--console-canvas);
        }
        .q-tabs { max-width: 100%; }
        .q-tab { min-height: 47px; padding: 0 17px; text-transform: none; }
        .q-tab__label { font-size: 14px; font-weight: 500; letter-spacing: 0; }
        .q-tab__icon { font-size: 19px; }
        .q-tab--inactive { color: var(--console-muted); opacity: 1; }
        .q-tab--active { color: var(--console-primary); }
        .q-tab__indicator { height: 2px; background: var(--console-primary); }
        .q-tab-panels { width: 100%; background: var(--console-canvas); }
        .q-tab-panel { padding: 32px 32px 40px; }
        .q-tab-panel .q-tab-panel { padding: 21px 0 0; }
        .page-heading { margin-bottom: 20px; }
        .page-heading .text-xl, .page-heading .text-2xl {
            font-size: 20px; line-height: 1.4; font-weight: 650;
        }
        .page-heading .text-sm { color: var(--console-muted); }
        .q-card {
            max-width: 100%; border: 1px solid var(--console-line);
            border-radius: 12px; box-shadow: none !important; padding: 24px;
        }
        .config-surface, .config-surface.q-card {
            width: 100%; min-width: 0; padding: 0;
            border: 0; border-radius: 0; box-shadow: none !important;
            background: transparent;
        }
        .config-toolbar {
            display: flex; align-items: flex-end; flex-wrap: wrap;
            width: 100%; gap: 12px; padding-bottom: 21px;
            border-bottom: 1px solid var(--console-line);
        }
        .config-toolbar > .q-field { flex: 1 1 230px; min-width: 0; }
        .config-toolbar > .q-btn { flex: 0 0 auto; }
        .config-actions {
            width: 100%; display: flex; align-items: center;
            flex-wrap: wrap; gap: 10px; padding-top: 20px;
            border-top: 1px solid var(--console-line);
        }
        .q-btn {
            min-height: 40px; border-radius: 8px; padding: 8px 16px;
            font-size: 14px; font-weight: 500; text-transform: none;
            letter-spacing: 0; box-shadow: none !important;
        }
        .q-btn::before { box-shadow: none !important; }
        .q-btn .q-icon { font-size: 19px; }
        .q-btn--round { padding: 8px; min-width: 36px; min-height: 36px; }
        .q-btn--outline::before { border-color: #cbd5d1; }
        .q-btn--flat { padding: 7px 11px; }
        .q-btn:focus-visible { outline: 3px solid #c7c5fc; outline-offset: 2px; }
        .q-field { min-width: 0; max-width: 100%; font-size: 14px; }
        .q-field__control { border-radius: 8px !important; min-height: 48px; background: #fff; }
        .q-field--filled .q-field__control { background: #f5f7f7; }
        .q-field--outlined .q-field__control::before { border-color: #cfd8db; }
        .q-field--standard .q-field__control::before { border-color: #cfd8db; }
        .q-field__native, .q-field__input { color: var(--console-ink); font-size: 14px; }
        .q-field__label { font-size: 14px; color: var(--console-muted); }
        .q-field__bottom { padding: 5px 0 0; color: var(--console-muted); }
        .q-field__append { padding-left: 8px; }
        .q-field--focused .q-field__control { background-color: #fbfdfc; }
        .quick-form { width: 100%; min-width: 0; padding: 22px 0; gap: 22px; }
        .form-grid {
            display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
            width: 100%; min-width: 0; gap: 19px 22px;
        }
        .form-grid > *, .quick-form > * { min-width: 0; max-width: 100%; }
        .form-grid .q-field, .form-grid .nicegui-column { width: 100%; }
        .interval-fields { grid-template-columns: repeat(3, minmax(0, 1fr)); }
        .runtime-strip {
            display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
            width: 100%; gap: 0;
            padding: 15px 0; background: #f7f8fc;
            border: 1px solid var(--console-line); border-radius: 10px;
        }
        .runtime-item { flex: 1 1 160px; min-width: 0; padding: 0 19px; }
        .runtime-item + .runtime-item { border-left: 1px solid var(--console-line); }
        .runtime-item .text-xs, .runtime-item .text-sm { color: var(--console-muted); }
        .runtime-item .font-semibold { font-variant-numeric: tabular-nums; }
        .q-expansion-item { width: 100%; min-width: 0; }
        .q-expansion-item__container { min-width: 0; }
        .q-expansion-item > .q-expansion-item__container > .q-item {
            min-height: 45px; padding: 10px 13px; border-radius: 6px;
        }
        .q-expansion-item > .q-expansion-item__container > .q-item:hover {
            background: #f4f7f6;
        }
        .advanced-editor {
            width: 100%; min-width: 0; margin-top: 4px;
            border-top: 1px solid var(--console-line); padding-top: 6px;
        }
        .advanced-editor .q-expansion-item__content { min-width: 0; overflow: auto; }
        .nicegui-json-editor, .jsoneditor, .jse-main, .jse-tree-mode {
            max-width: 100%; min-width: 0;
        }
        .jsoneditor { border-color: var(--console-line); }
        .jsoneditor-menu { background: #526b62; border-color: #526b62; }
        .q-table__container { max-width: 100%; box-shadow: none; border-radius: 6px; }
        .q-table__middle { overflow-x: auto; }
        .q-table thead tr { background: #f7f9f9; }
        .q-table th { color: #536066; font-weight: 600; font-size: 12px; }
        .q-table td { font-size: 13px; border-color: #edf0f1; }
        .task-heading {
            width: 100%; display: flex; align-items: center;
            justify-content: space-between; flex-wrap: wrap;
            gap: 10px; margin-bottom: 24px;
        }
        .task-heading .text-xl { font-size: 25px; line-height: 1.4; letter-spacing: -.6px; }
        .task-heading .text-sm { color: var(--console-muted); }
        .task-update-hint { display: flex; align-items: center; gap: 6px; color: var(--console-muted); font-size: 12px; }
        .task-summary {
            display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
            width: 100%; gap: 16px; margin-bottom: 26px;
        }
        .task-summary-item {
            display: flex; align-items: center; justify-content: space-between;
            min-width: 0; padding: 20px 24px; border: 1px solid var(--console-line);
            border-radius: 12px; background: #fff; box-shadow: 0 2px 5px #20243a03;
        }
        .summary-label { color: var(--console-muted); font-size: 13px; }
        .summary-value { margin-top: 6px; color: var(--console-ink); font-size: 30px; font-weight: 650; line-height: 1.25; font-variant-numeric: tabular-nums; }
        .summary-icon { display: flex; align-items: center; justify-content: center; flex: 0 0 42px; width: 42px; height: 42px; border-radius: 11px; color: var(--console-primary); background: var(--console-primary-soft); }
        .task-summary-item:nth-child(2) .summary-icon { background: #eaf8f2; color: #19966b; }
        .task-summary-item:nth-child(3) .summary-icon { background: #fff4e8; color: #d28c2c; }
        .task-toolbar {
            width: 100%; display: flex; align-items: center;
            flex-wrap: wrap; gap: 12px; margin-bottom: 18px;
        }
        .task-search { flex: 1 1 240px; max-width: 360px; min-width: 0; }
        .task-status-filter { width: 148px; flex: 0 0 148px; }
        .task-toolbar .q-field__control,
        .task-toolbar .q-field--dense .q-field__control {
            min-height: 42px; height: 42px;
        }
        .task-toolbar .q-field__marginal { height: 42px; }
        .task-toolbar .q-btn { min-height: 42px; }
        .task-add-button { box-shadow: 0 3px 8px #4f46e51c !important; }
        .task-mobile-list { display: none; }
        .record-toolbar {
            width: 100%; display: flex; flex-wrap: nowrap;
            align-items: flex-start; gap: 10px; margin-bottom: 12px;
        }
        .record-search { flex: 1 1 0; min-width: 0; }
        .record-toolbar > .q-btn { flex: 0 0 40px; width: 40px; padding: 8px; }
        .log-status { min-width: 0; overflow-wrap: anywhere; }
        .run-log .page-heading { margin-bottom: 0; }
        .run-log-filters { display: flex; align-items: start; gap: 12px; }
        .run-log-task { flex: 1 1 200px; }
        .run-log-account { flex: 1 1 240px; }
        .run-log-outcome { flex: 0 1 160px; }
        .run-log-summary { color: var(--console-muted); font-size: 13px; }
        .run-log-section-title { width: 100%; font-size: 14px; font-weight: 600; padding: 0 0 10px; }
        .history-heading { margin-top: 25px; }
        .account-state-row { width: 100%; min-width: 0; padding: 14px 0; border-top: 1px solid var(--console-line); }
        .account-result-header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px; width: 100%; min-width: 0; }
        .account-result-name { flex: 1 1 130px; min-width: 0; font-weight: 600; overflow-wrap: anywhere; }
        .account-state-times { display: flex; flex-wrap: wrap; gap: 6px 24px; margin: 8px 0 6px; color: var(--console-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
        .account-state-reply, .run-log-reply { overflow-wrap: anywhere; white-space: pre-wrap; line-height: 1.65; }
        .run-log-entry { display: flex; gap: 12px; width: 100%; min-width: 0; padding: 16px 0; border-top: 1px solid var(--console-line); }
        .run-log-entry > .q-icon { flex: 0 0 19px; margin-top: 3px; }
        .run-log-entry-body { flex: 1 1 0; min-width: 0; }
        .run-log-time { color: var(--console-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
        .run-log-empty { padding: 20px 0; color: var(--console-muted); }
        .task-account-results { margin-top: 14px; border-top: 1px solid var(--console-line); }
        .task-account-result { padding: 14px 0; min-width: 0; border-bottom: 1px solid var(--console-line); }
        .task-account-result:last-child { border-bottom: 0; }
        .account-result-times { margin: 10px 0 !important; gap: 7px !important; }
        .account-result-reply { display: flex; flex-direction: column; gap: 4px; overflow-wrap: anywhere; white-space: pre-wrap; line-height: 1.65; }
        .account-result-label { font-weight: 600; }
        .outcome-success .account-result-label { color: #17724e; }
        .outcome-failed .account-result-label { color: #b83232; }
        .outcome-unconfirmed .account-result-label { color: #94620a; }
        .task-table {
            width: 100%; min-width: 0; border: 1px solid var(--console-line);
            border-radius: 12px; overflow: hidden; background: #fff;
            box-shadow: 0 2px 5px #20243a03;
        }
        .task-table .q-table__middle { width: 100%; max-width: 100%; overflow-x: auto; }
        .task-table table { width: 100%; min-width: 960px; table-layout: auto; }
        .task-table .q-table thead tr { height: 48px; background: #fbfbfe; }
        .task-table .q-table th {
            height: 48px; padding: 12px 16px; color: #7b8397;
            font-size: 13px; font-weight: 500; white-space: nowrap;
            border-bottom: 1px solid var(--console-line);
        }
        .task-table .q-table tbody td {
            height: 88px; padding: 17px 16px; vertical-align: middle;
            color: var(--console-ink); line-height: 1.5; font-size: 13px;
        }
        .task-table .q-table tbody tr:hover td { background: #f9f9ff; }
        .task-table .q-table th:last-child,
        .task-table .q-table td:last-child:not([colspan]) {
            position: sticky; right: 0; z-index: 2;
            background: #fff; box-shadow: -7px 0 9px -9px #3d4b5370;
        }
        .task-table .q-table th:last-child { z-index: 3; background: #fbfbfe; }
        .task-table .q-table tbody tr:hover td:last-child:not([colspan]) {
            background: #f9f9ff;
        }
        .task-table .q-table__bottom {
            min-height: 56px; padding: 10px 18px; color: var(--console-muted);
            border-top: 1px solid var(--console-line); font-size: 12px;
        }
        .task-table .q-btn {
            min-height: 30px; padding: 4px 7px; font-size: 13px;
        }
        .task-table .q-btn--round { min-width: 30px; width: 30px; }
        .task-table .q-btn .q-icon { font-size: 17px; }
        .task-name-cell { display: flex; align-items: center; gap: 11px; min-width: 0; }
        .task-name-icon { display: flex; align-items: center; justify-content: center; width: 34px; height: 36px; flex: 0 0 34px; border-radius: 9px; background: #f0efff; color: #746cef; }
        .task-name-text { min-width: 0; }
        .task-name-link, .task-table .task-name-link {
            display: block; max-width: 190px; padding: 0; min-height: 25px;
            overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
            border: 0; background: transparent; font: inherit; cursor: pointer;
            color: var(--console-ink); font-weight: 650; text-align: left;
        }
        .task-name-link:hover { color: var(--console-primary); }
        .task-name-link:focus-visible { outline: 2px solid var(--console-primary); outline-offset: 3px; }
        .task-cell-target {
            max-width: 250px; overflow: hidden;
            text-overflow: ellipsis; white-space: nowrap;
        }
        .task-cell-secondary {
            max-width: 250px; margin-top: 3px; overflow: hidden;
            color: #7a858b; font-size: 12px; line-height: 1.5;
            text-overflow: ellipsis; white-space: nowrap;
        }
        .task-status {
            display: inline-flex; align-items: center; gap: 5px;
            min-height: 25px; padding: 2px 7px; border: 1px solid #dce2e5;
            border-radius: 7px; font-size: 12px; line-height: 18px;
            white-space: nowrap;
        }
        .task-status .q-icon { font-size: 14px; }
        .task-status-positive { color: #23845e; background: #edf9f2; border-color: #dbf0e4; }
        .task-status-warning { color: #94620a; background: #fff8e8; border-color: #f0dfb7; }
        .task-status-negative { color: #b83232; background: #fff2f1; border-color: #f0ceca; }
        .task-status-neutral { color: #647078; background: #f7f8f9; border-color: #dde2e6; }
        .task-status-info { color: #2863a0; background: #eef5fc; border-color: #d0e1f3; }
        .q-dialog .q-card.task-editor-card {
            display: flex; flex-direction: column; gap: 0; padding: 0;
            width: 860px; max-width: calc(100vw - 40px); max-height: calc(100dvh - 64px);
            overflow: hidden; border-radius: 16px; box-shadow: 0 20px 80px #20243a26 !important;
        }
        .task-editor-header {
            display: flex; align-items: center; justify-content: space-between;
            width: 100%; flex: 0 0 auto; gap: 12px; padding: 17px 24px;
            border-bottom: 1px solid var(--console-line); background: #fff;
        }
        .task-editor-header .text-xl { font-size: 18px; font-weight: 600; }
        .task-editor-header .q-btn { flex: 0 0 auto; }
        .task-editor-body {
            width: 100%; min-height: 0; min-width: 0; flex: 1 1 auto;
            padding: 24px; overflow: auto; background: #fff;
        }
        .task-editor-body .config-toolbar { gap: 10px; padding-bottom: 17px; }
        .task-editor-body .quick-form { gap: 18px; padding: 20px 0; }
        .task-editor-body .runtime-strip { margin-top: 0; }
        .task-editor-body .runtime-item { padding: 0 12px; }
        .task-editor-body .form-grid { gap: 17px 18px; }
        .task-editor-footer {
            display: flex; align-items: center; justify-content: flex-end;
            width: 100%; flex: 0 0 auto; gap: 10px; padding: 13px 24px;
            border-top: 1px solid var(--console-line); background: #fff;
        }
        .q-dialog .q-card.login-dialog-card {
            display: flex; flex-direction: column; gap: 0; padding: 0;
            width: 620px; max-width: calc(100vw - 40px); max-height: 90vh;
            overflow: hidden; border-radius: 8px;
        }
        .login-dialog-header {
            display: flex; align-items: center; justify-content: space-between;
            width: 100%; flex: 0 0 auto; gap: 12px; padding: 17px 24px;
            border-bottom: 1px solid var(--console-line);
        }
        .login-dialog-header .text-xl { font-size: 18px; font-weight: 600; }
        .login-dialog-header .q-btn { flex: 0 0 auto; }
        .login-dialog-body {
            width: 100%; min-width: 0; min-height: 0; flex: 1 1 auto;
            padding: 22px 24px; overflow: auto;
        }
        .login-dialog-body > .nicegui-column { width: 100%; min-width: 0; }
        .login-dialog-footer {
            display: flex; align-items: center; justify-content: flex-end;
            width: 100%; flex: 0 0 auto; gap: 10px; padding: 13px 24px;
            border-top: 1px solid var(--console-line); background: #fafbfb;
        }
        .mobile-drawer-dialog .q-dialog__inner { padding: 0; }
        .q-dialog .q-card.mobile-drawer-card {
            display: flex; flex-direction: column; gap: 0; padding: 0;
            width: 264px; max-width: calc(100vw - 56px);
            height: 100dvh; max-height: 100dvh;
            overflow: hidden; border: 0; border-radius: 0; background: #fff;
        }
        .mobile-drawer-brand {
            display: flex; align-items: center; justify-content: space-between;
            width: 100%; flex: 0 0 auto; min-height: 68px;
            gap: 12px; padding: 14px 20px;
            border-bottom: 1px solid var(--console-line);
        }
        .mobile-drawer-title { font-size: 16px; font-weight: 650; white-space: nowrap; }
        .mobile-drawer-brand .q-btn { flex: 0 0 auto; }
        .q-dialog__inner > div { max-width: calc(100vw - 28px); }
        .q-dialog .q-card { padding: 24px; }
        .q-menu { border: 1px solid var(--console-line); border-radius: 6px; box-shadow: 0 5px 18px #20282b16; }
        .q-notification { border-radius: 6px; }
        .q-dialog__backdrop { background: #20243a66; backdrop-filter: blur(3px); }
        .auth-heading { align-self: center; margin-top: max(40px, 12dvh); font-size: 25px; letter-spacing: -.7px; }
        .auth-intro { align-self: center; margin: 4px 0 26px; font-size: 14px; color: var(--console-muted); }
        .auth-container { padding: 0 20px 40px; }
        .auth-card { max-width: 420px; gap: 20px; padding: 32px; box-shadow: 0 12px 40px #20243a08 !important; }
        .q-separator { background: var(--console-line); }
        .q-toggle__label, .q-checkbox__label, .q-radio__label { font-size: 14px; }
        .app-shell code, .app-shell pre { max-width: 100%; overflow-x: auto; }
        @media (min-width: 901px) and (max-width: 1200px) {
            .app-workspace { grid-template-columns: 174px minmax(0, 1fr); }
            .app-sidebar { padding: 26px 10px; }
            .app-sidebar .q-tab { padding: 0 14px; }
            .q-tab-panel { padding: 26px 24px 32px; }
            .task-table .q-table th, .task-table .q-table tbody td { padding-left: 12px; padding-right: 12px; }
            .task-name-icon { display: none; }
        }
        @media (max-width: 900px) {
            .app-shell { padding: 0; }
            .app-header {
                position: sticky; top: 0; z-index: 10; min-height: 56px;
                padding: 10px 16px; gap: 10px; background: #fff;
                border-bottom: 1px solid var(--console-line);
            }
            .app-brand { flex-wrap: nowrap; gap: 8px; }
            .app-header-status, .app-header .app-mark,
            .app-header .app-subtitle { display: none; }
            .app-title, .app-header .text-2xl { font-size: 17px; }
            .app-workspace {
                display: block; min-height: calc(100dvh - 56px);
                border: 0; border-radius: 0; background: var(--console-canvas);
            }
            .app-sidebar-frame { display: none; }
            .mobile-menu-toggle.q-btn { display: inline-flex; flex: 0 0 auto; }
            .app-main { border-radius: 0; }
            .q-tab { min-height: 44px; padding: 0 12px; }
            .q-tab__label { font-size: 13px; }
            .q-tab-panel { padding: 24px 16px 28px; }
            .q-tab-panel .q-tab-panel { padding: 18px 0 0; }
            .q-card { padding: 17px; }
            .config-toolbar { align-items: stretch; gap: 10px; padding-bottom: 18px; }
            .config-toolbar > .q-field { flex-basis: 100%; }
            .config-toolbar > .q-btn { min-height: 36px; }
            .form-grid { grid-template-columns: minmax(0, 1fr); gap: 17px; }
            .quick-form { padding: 19px 0; gap: 19px; }
            .config-actions { gap: 8px; }
            .runtime-strip { padding: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .runtime-item { flex-basis: 50%; padding: 12px 14px; }
            .runtime-item + .runtime-item { border-left: 0; }
            .runtime-item:nth-child(even) { border-left: 1px solid var(--console-line); }
            .runtime-item:nth-child(n+3) { border-top: 1px solid var(--console-line); }
            .app-shell .min-w-\[240px\], .app-shell .min-w-\[220px\],
            .app-shell .min-w-\[200px\] { min-width: 0 !important; }
            .task-heading { margin-bottom: 16px; }
            .task-heading .text-xl { font-size: 22px; }
            .task-heading .text-sm { font-size: 12px; }
            .task-update-hint { font-size: 11px; }
            .task-summary { gap: 10px; margin-bottom: 22px; }
            .task-summary-item { padding: 14px; border-radius: 11px; }
            .summary-label { font-size: 12px; }
            .summary-value { font-size: 26px; }
            .summary-icon { display: none; }
            .task-toolbar { gap: 8px; margin-bottom: 16px; }
            .task-toolbar > .q-space { display: none; }
            .task-search { flex-basis: 100%; max-width: none; }
            .task-status-filter { flex: 1 1 0; width: 0; }
            .task-add-button.q-btn { flex: 0 0 auto; padding: 7px 12px; }
            .task-refresh-button.q-btn {
                width: 42px; min-width: 42px; height: 42px;
                flex: 0 0 42px; padding: 8px;
            }
            .task-table { display: none; }
            .task-mobile-list { display: block; border-radius: 0; background: transparent; }
            .task-mobile-list .q-table__grid-content { display: flex; gap: 12px; }
            .task-mobile-list .q-table__bottom { padding: 12px 0; }
            .task-mobile-card {
                width: 100%; min-width: 0; border: 1px solid var(--console-line);
                border-radius: 12px; background: #fff; overflow: hidden;
                box-shadow: 0 2px 5px #20243a03;
            }
            .task-card-header { display: flex; align-items: center; padding: 4px 8px 0 14px; }
            .task-card-toggle {
                display: flex; align-items: center; gap: 8px; flex: 1 1 0;
                min-width: 0; padding: 10px 0; border: 0; background: transparent;
                color: var(--console-ink); font: inherit; text-align: left; cursor: pointer;
            }
            .task-card-toggle:focus-visible { outline: 2px solid var(--console-primary); outline-offset: 2px; }
            .task-card-title-group { display: flex; flex-direction: column; gap: 4px; min-width: 0; flex: 1 1 0; }
            .task-card-name { font-size: 15px; font-weight: 600; overflow-wrap: anywhere; line-height: 1.45; }
            .task-card-target { font-size: 12px; color: var(--console-muted); overflow-wrap: anywhere; line-height: 1.5; }
            .task-card-chevron { flex: 0 0 20px; color: #87939b; transition: transform 150ms ease; }
            .task-card-chevron.is-expanded { transform: rotate(180deg); }
            .task-card-controls { display: flex; align-items: center; gap: 4px; flex: 0 0 auto; margin-left: 4px; }
            .task-card-run.q-btn, .task-card-control.q-btn {
                width: 40px; min-width: 40px; height: 40px; min-height: 40px;
                flex: 0 0 40px;
            }
            .task-card-run.q-btn { background: var(--console-primary-soft); }
            .task-card-control.q-btn { background: #f5f6f8; }
            .task-card-meta {
                display: flex; align-items: center; justify-content: space-between;
                flex-wrap: wrap; gap: 8px; padding: 0 14px 14px;
            }
            .task-card-next { display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: var(--console-muted); font-variant-numeric: tabular-nums; }
            .task-card-details { padding: 14px 14px 8px; border-top: 1px solid #edf0f2; background: #fafbfc; }
            .task-card-details dl { margin: 0; display: grid; gap: 12px; }
            .task-card-details dl > div { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 10px; font-size: 12px; }
            .task-card-details dt { color: var(--console-muted); }
            .task-card-details dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
            .task-card-detail-note { display: block; margin-top: 3px; color: var(--console-muted); }
            .task-card-actions { display: flex; align-items: center; gap: 8px; margin-top: 14px; padding-top: 8px; border-top: 1px solid var(--console-line); }
            .task-card-actions > .q-btn:last-child { margin-left: auto; }
            .task-account-result { overflow-wrap: anywhere; font-size: 12px; }
            .run-log-filters { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px; }
            .run-log-task { grid-column: 1 / -1; }
            .run-log-filters > .q-field { width: 100%; min-width: 0; }
            .account-state-times { display: grid; gap: 5px; }
            .run-log-entry { gap: 9px; }
            .run-log-entry .account-result-header { align-items: flex-start; }
            .task-account-selector .q-select .q-chip { max-width: 100%; height: auto; min-height: 24px; }
            .task-account-selector .q-chip__content,
            .task-account-selector .q-chip__content .ellipsis {
                white-space: normal; overflow-wrap: anywhere; overflow: visible;
            }
            .proxy-actions, .proxy-node-row {
                display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
                gap: 8px; align-items: stretch;
            }
            .proxy-actions > .q-btn, .proxy-node-row > .q-btn { width: 100%; min-width: 0; padding: 8px; }
            .proxy-node-row > .q-field { grid-column: 1 / -1; width: 100%; margin-bottom: 4px; }
            .q-card.log-surface { border: 0; border-radius: 0; padding: 0; }
            .log-surface > .text-md { font-size: 18px; }
            .log-controls { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 10px; }
            .log-controls > .q-field { width: 100%; min-width: 0; }
            .log-path { grid-column: 1 / -1; }
            .log-output { height: 300px; }
            .log-output .nicegui-column, .log-output .q-scrollarea__content { min-width: 0; max-width: 100%; }
            .log-output .nicegui-column, .log-output .log-line { white-space: pre-wrap !important; overflow-wrap: anywhere; }
            .log-footer { align-items: flex-start; }
            .log-status { flex: 1 1 150px; }
            .record-toolbar .q-field__control { min-height: 40px; height: 40px; }
            .record-toolbar .q-field__marginal { height: 40px; }
            .record-toolbar > .q-btn { height: 40px; }
            .q-dialog .q-card.task-editor-card {
                width: calc(100vw - 20px); max-width: calc(100vw - 20px);
                max-height: calc(100dvh - 24px); border-radius: 14px;
            }
            .task-editor-header { padding: 13px 17px; }
            .task-editor-header .text-xl { font-size: 17px; }
            .task-editor-body { padding: 17px; }
            .task-editor-body .runtime-item { padding: 11px 12px; }
            .task-editor-footer { padding: 11px 17px; }
            .q-dialog .q-card.login-dialog-card {
                width: calc(100vw - 20px); max-width: calc(100vw - 20px);
                max-height: calc(100dvh - 24px);
            }
            .login-dialog-header { padding: 13px 17px; }
            .login-dialog-header .text-xl { font-size: 17px; }
            .login-dialog-body { padding: 17px; }
            .login-dialog-footer { padding: 11px 17px; }
        }
        @media (min-width: 600px) and (max-width: 900px) {
            .task-mobile-list .q-table__grid-content { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { scroll-behavior: auto !important; transition: none !important; animation: none !important; }
        }
        """
    )
