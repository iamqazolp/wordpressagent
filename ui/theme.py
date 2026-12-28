"""
ui/theme.py
Refined Editorial & Media Workbench design system for WordPress Agent — cool alabaster canvas,
crisp midnight header, pure white surfaces, purposeful indigo primary actions, WCAG AA contrast,
Vietnamese-first typography (Be Vietnam Pro + JetBrains Mono), full keyboard a11y, and mobile breakpoints.
"""
from __future__ import annotations

from html import escape
import gradio as gr

THEME_HEAD_HTML: str = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&display=swap" rel="stylesheet">
""".strip()

FORCE_LIGHT_JS: str = """
() => {
    document.documentElement.lang = 'vi';
    document.body.classList.remove('dark');
    document.documentElement.classList.remove('dark');
    const LABEL_VI = 'Kéo thả tệp vào đây hoặc bấm chọn';
    const ZONE_SEL = '.gradio-file, [data-testid="file-upload"], .upload-container';

    const localizeZone = (zone) => {
        if (!zone) return;
        const walker = document.createTreeWalker(zone, NodeFilter.SHOW_TEXT);
        const nodes = [];
        let n;
        while ((n = walker.nextNode())) nodes.push(n);
        let replacedMain = false;
        nodes.forEach((node) => {
            const txt = (node.nodeValue || '').trim();
            if (!txt) return;
            if (/^Drop\\s+(File|Files|Image|Images)\\s+Here$/i.test(txt)) {
                node.nodeValue = LABEL_VI;
                replacedMain = true;
            } else if (/^-\\s*or\\s*-$/i.test(txt) || /^or$/i.test(txt)) {
                node.nodeValue = '';
                if (node.parentElement && node.parentElement.classList.contains('or')) {
                    node.parentElement.style.display = 'none';
                }
            } else if (/^Click\\s+to\\s+Upload$/i.test(txt)) {
                node.nodeValue = replacedMain ? '' : LABEL_VI;
                replacedMain = true;
            }
        });
    };

    const hardenBridgesAndAria = (root) => {
        if (!root || !root.querySelectorAll) return;
        // Keep hidden JS-bridge inputs out of keyboard Tab order & screen readers
        root.querySelectorAll('.wpa-vlist-bridge, .wpa-vlist-bridge input, .wpa-vlist-bridge textarea').forEach((el) => {
            el.setAttribute('tabindex', '-1');
            el.setAttribute('aria-hidden', 'true');
        });
        root.querySelectorAll('.wpa-vlist').forEach((el) => {
            if (!el.getAttribute('role')) el.setAttribute('role', 'list');
            if (!el.getAttribute('aria-label')) el.setAttribute('aria-label', 'Danh sách ảnh');
        });
        // Add live-region semantics for dynamic status banners
        root.querySelectorAll('.wpa-live-status, .wpa-studio-bar, .wpa-sync-banner, .wpa-create-feedback, .wpa-filter-meta').forEach((el) => {
            if (!el.getAttribute('role')) el.setAttribute('role', 'status');
            if (!el.getAttribute('aria-live')) el.setAttribute('aria-live', 'polite');
        });
        root.querySelectorAll('.wpa-conflict-banner').forEach((el) => {
            if (!el.getAttribute('role')) el.setAttribute('role', 'alert');
            if (!el.getAttribute('aria-live')) el.setAttribute('aria-live', 'assertive');
        });
        // Localize Gradio ImageEditor crop confirmation buttons & wire 1-step commit
        root.querySelectorAll('.wpa-crop-host button').forEach((btn) => {
            if (btn.classList.contains('wpa-crop-commit-btn')) return;
            const txt = (btn.textContent || '').trim();
            const aria = (btn.getAttribute('aria-label') || '').trim();
            if (/confirm\\s*crop/i.test(txt) || /confirm\\s*crop/i.test(aria)) {
                if (!btn.dataset.wpaLocalized) {
                    btn.dataset.wpaLocalized = '1';
                    btn.setAttribute('aria-label', 'Cắt & Áp dụng');
                    const walker = document.createTreeWalker(btn, NodeFilter.SHOW_TEXT);
                    let tn;
                    while ((tn = walker.nextNode())) {
                        if (/confirm\\s*crop/i.test(tn.nodeValue || '')) {
                            tn.nodeValue = (tn.nodeValue || '').replace(/confirm\\s*crop/i, 'Cắt & Áp dụng');
                        }
                    }
                    btn.addEventListener('click', () => {
                        const host = btn.closest('.wpa-crop-host');
                        const commit = host ? host.querySelector('.wpa-crop-commit-btn') : null;
                        if (commit) {
                            window.setTimeout(() => commit.click(), 180);
                        }
                    });
                }
            } else if (/^cancel$/i.test(txt) || /^cancel\\s*crop$/i.test(aria)) {
                if (!btn.dataset.wpaLocalized) {
                    btn.dataset.wpaLocalized = '1';
                    btn.setAttribute('aria-label', 'Hủy cắt');
                    const walker = document.createTreeWalker(btn, NodeFilter.SHOW_TEXT);
                    let tn;
                    while ((tn = walker.nextNode())) {
                        if (/^\\s*cancel\\s*$/i.test(tn.nodeValue || '')) {
                            tn.nodeValue = 'Hủy cắt';
                        }
                    }
                }
            }
        });
    };

    const TOAST_VI = { 'info': 'Thông báo', 'warning': 'Lưu ý', 'error': 'Lỗi', 'success': 'Thành công' };
    const localizeGradioText = (root) => {
        root.querySelectorAll('input[placeholder="Search..."]').forEach((el) => {
            el.setAttribute('placeholder', 'Tìm trong bảng...');
            el.setAttribute('aria-label', 'Tìm trong bảng');
        });
        root.querySelectorAll('.toast-title').forEach((el) => {
            const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
            let n;
            while ((n = walker.nextNode())) {
                const vi = TOAST_VI[(n.nodeValue || '').trim().toLowerCase()];
                if (vi) n.nodeValue = vi;
            }
        });
        root.querySelectorAll('button.calendar:not([aria-label])').forEach((el) => {
            el.setAttribute('aria-label', 'Mở lịch chọn ngày giờ');
        });
    };

    const localizeAll = (root) => {
        if (!root || !root.querySelectorAll) return;
        localizeGradioText(root);
        if (root.matches && root.matches(ZONE_SEL)) {
            localizeZone(root);
        }
        root.querySelectorAll(ZONE_SEL).forEach(localizeZone);
        hardenBridgesAndAria(root);
    };

    const syncHeaderHeight = () => {
        const hdr = document.querySelector('.wpa-header-row');
        if (!hdr) return;
        const h = Math.ceil(hdr.getBoundingClientRect().height);
        if (h > 0) {
            document.documentElement.style.setProperty('--wpa-header-h', `${h}px`);
        }
        if (!window.__wpaHeaderResizeObserver && typeof ResizeObserver !== 'undefined') {
            const ro = new ResizeObserver(() => {
                const nh = Math.ceil(hdr.getBoundingClientRect().height);
                if (nh > 0) document.documentElement.style.setProperty('--wpa-header-h', `${nh}px`);
            });
            ro.observe(hdr);
            window.__wpaHeaderResizeObserver = ro;
        }
    };

    localizeAll(document.body);
    syncHeaderHeight();

    // === Interactive 60fps Visual Cropper (Pointer Events + Aspect-Ratio Lock + Live Pixel Readout) ===
    const RATIO_MAP = { 'free': null, '1:1': 1, '4:3': 4 / 3, '16:9': 16 / 9, '3:4': 3 / 4 };

    const syncCropBoxDOM = (root) => {
        if (!root) return;
        const box = root.querySelector('.wpa-crop-box');
        if (!box) return;
        const x = parseFloat(root.dataset.cropX || '0.08');
        const y = parseFloat(root.dataset.cropY || '0.08');
        const w = parseFloat(root.dataset.cropW || '0.84');
        const h = parseFloat(root.dataset.cropH || '0.84');
        box.style.left = `${(x * 100).toFixed(3)}%`;
        box.style.top = `${(y * 100).toFixed(3)}%`;
        box.style.width = `${(w * 100).toFixed(3)}%`;
        box.style.height = `${(h * 100).toFixed(3)}%`;
        const ow = parseInt(root.dataset.origW || '0', 10);
        const oh = parseInt(root.dataset.origH || '0', 10);
        const dimsEl = root.querySelector('.wpa-crop-dims');
        if (dimsEl && ow > 0 && oh > 0) {
            const pw = Math.max(2, Math.round(w * ow));
            const ph = Math.max(2, Math.round(h * oh));
            const r = root.dataset.ratio || 'free';
            dimsEl.textContent = r === 'free' ? `${pw} × ${ph} px` : `${pw} × ${ph} px · ${r}`;
        }
    };

    const setCropState = (root, x, y, w, h) => {
        const minS = 0.05;
        w = Math.max(minS, Math.min(1, w));
        h = Math.max(minS, Math.min(1, h));
        x = Math.max(0, Math.min(1 - w, x));
        y = Math.max(0, Math.min(1 - h, y));
        root.dataset.cropX = x.toFixed(6);
        root.dataset.cropY = y.toFixed(6);
        root.dataset.cropW = w.toFixed(6);
        root.dataset.cropH = h.toFixed(6);
        syncCropBoxDOM(root);
    };

    const snapCropToRatio = (root, ratioKey) => {
        root.dataset.ratio = ratioKey;
        root.querySelectorAll('.wpa-crop-ratio-btn').forEach((b) => {
            const active = b.dataset.ratio === ratioKey;
            b.classList.toggle('active', active);
            b.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
        const targetAspect = RATIO_MAP[ratioKey];
        if (!targetAspect) {
            syncCropBoxDOM(root);
            return;
        }
        const ow = parseFloat(root.dataset.origW || '1');
        const oh = parseFloat(root.dataset.origH || '1');
        const imgAspect = ow / Math.max(1, oh);
        let nw, nh;
        if (imgAspect >= targetAspect) {
            nh = 0.88;
            nw = (nh * targetAspect) / imgAspect;
        } else {
            nw = 0.88;
            nh = (nw * imgAspect) / targetAspect;
        }
        setCropState(root, (1 - nw) / 2, (1 - nh) / 2, nw, nh);
    };

    const pushCropPayload = (root) => {
        const bridgeId = root.dataset.bridge;
        if (!bridgeId) return;
        const host = document.getElementById(bridgeId);
        const inp = host ? host.querySelector('input, textarea') : null;
        if (!inp) return;
        const payload = JSON.stringify({
            x: parseFloat(root.dataset.cropX || '0'),
            y: parseFloat(root.dataset.cropY || '0'),
            w: parseFloat(root.dataset.cropW || '1'),
            h: parseFloat(root.dataset.cropH || '1'),
            ts: Date.now(),
        });
        const proto = inp.tagName === 'TEXTAREA'
            ? window.HTMLTextAreaElement.prototype
            : window.HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
        if (setter) setter.call(inp, payload);
        else inp.value = payload;
        inp.dispatchEvent(new Event('input', { bubbles: true }));
        inp.dispatchEvent(new Event('change', { bubbles: true }));
    };

    const initCroppers = (scope) => {
        if (!scope || !scope.querySelectorAll) return;
        scope.querySelectorAll('.wpa-cropper').forEach((root) => {
            if (!root.dataset.wpaCropInit) {
                root.dataset.wpaCropInit = '1';
                syncCropBoxDOM(root);
            }
        });
    };
    initCroppers(document.body);

    if (!window.__wpaCropperBound) {
        let drag = null;

        document.addEventListener('click', (ev) => {
            const ratioBtn = ev.target && ev.target.closest ? ev.target.closest('.wpa-crop-ratio-btn') : null;
            if (ratioBtn) {
                const root = ratioBtn.closest('.wpa-cropper');
                if (root) snapCropToRatio(root, ratioBtn.dataset.ratio || 'free');
                return;
            }
            const resetBtn = ev.target && ev.target.closest ? ev.target.closest('.wpa-crop-reset-btn') : null;
            if (resetBtn) {
                const root = resetBtn.closest('.wpa-cropper');
                if (root) {
                    root.dataset.ratio = 'free';
                    root.querySelectorAll('.wpa-crop-ratio-btn').forEach((b) => {
                        const active = b.dataset.ratio === 'free';
                        b.classList.toggle('active', active);
                        b.setAttribute('aria-pressed', active ? 'true' : 'false');
                    });
                    setCropState(root, 0, 0, 1, 1);
                }
                return;
            }
            const applyBtn = ev.target && ev.target.closest ? ev.target.closest('.wpa-crop-apply-btn') : null;
            if (applyBtn) {
                const root = applyBtn.closest('.wpa-cropper');
                if (root) pushCropPayload(root);
            }
        });

        document.addEventListener('pointerdown', (ev) => {
            const handle = ev.target && ev.target.closest ? ev.target.closest('.wpa-crop-h') : null;
            const box = ev.target && ev.target.closest ? ev.target.closest('.wpa-crop-box') : null;
            if (!handle && !box) return;
            const root = (handle || box).closest('.wpa-cropper');
            const frame = root ? root.querySelector('.wpa-cropper-frame') : null;
            if (!root || !frame) return;
            const rect = frame.getBoundingClientRect();
            if (rect.width < 10 || rect.height < 10) return;
            ev.preventDefault();
            const targetEl = handle || box;
            if (targetEl.setPointerCapture) {
                try { targetEl.setPointerCapture(ev.pointerId); } catch (_) {}
            }
            drag = {
                root,
                rect,
                mode: handle ? handle.dataset.handle : 'move',
                startClientX: ev.clientX,
                startClientY: ev.clientY,
                x0: parseFloat(root.dataset.cropX || '0.08'),
                y0: parseFloat(root.dataset.cropY || '0.08'),
                w0: parseFloat(root.dataset.cropW || '0.84'),
                h0: parseFloat(root.dataset.cropH || '0.84'),
                imgAspect: parseFloat(root.dataset.origW || '1') / Math.max(1, parseFloat(root.dataset.origH || '1')),
                targetAspect: RATIO_MAP[root.dataset.ratio || 'free'] || null,
            };
            root.classList.add('is-dragging');
        });

        document.addEventListener('pointermove', (ev) => {
            if (!drag) return;
            const dx = (ev.clientX - drag.startClientX) / drag.rect.width;
            const dy = (ev.clientY - drag.startClientY) / drag.rect.height;
            const minS = 0.06;
            let x = drag.x0, y = drag.y0, w = drag.w0, h = drag.h0;

            if (drag.mode === 'move') {
                x = Math.max(0, Math.min(1 - w, drag.x0 + dx));
                y = Math.max(0, Math.min(1 - h, drag.y0 + dy));
                setCropState(drag.root, x, y, w, h);
                return;
            }

            let left = drag.x0;
            let top = drag.y0;
            let right = drag.x0 + drag.w0;
            let bottom = drag.y0 + drag.h0;

            if (drag.mode.includes('w')) left = Math.max(0, Math.min(right - minS, drag.x0 + dx));
            if (drag.mode.includes('e')) right = Math.min(1, Math.max(left + minS, drag.x0 + drag.w0 + dx));
            if (drag.mode.includes('n')) top = Math.max(0, Math.min(bottom - minS, drag.y0 + dy));
            if (drag.mode.includes('s')) bottom = Math.min(1, Math.max(top + minS, drag.y0 + drag.h0 + dy));

            w = right - left;
            h = bottom - top;

            if (drag.targetAspect) {
                const k = drag.targetAspect / drag.imgAspect; // w / h in normalized coords
                if (drag.mode === 'n' || drag.mode === 's') {
                    const cx = (left + right) / 2;
                    w = Math.min(1, h * k);
                    h = w / k;
                    left = Math.max(0, Math.min(1 - w, cx - w / 2));
                    if (drag.mode === 'n') top = bottom - h;
                } else {
                    const desiredH = w / k;
                    if (drag.mode.includes('n')) {
                        const maxH = bottom;
                        h = Math.min(maxH, Math.max(minS, desiredH));
                        w = h * k;
                        top = bottom - h;
                        if (drag.mode.includes('w')) left = right - w;
                    } else {
                        const maxH = 1 - top;
                        h = Math.min(maxH, Math.max(minS, desiredH));
                        w = h * k;
                        if (drag.mode.includes('w')) left = right - w;
                    }
                }
            }
            setCropState(drag.root, left, top, w, h);
        });

        const endDrag = () => {
            if (!drag) return;
            drag.root.classList.remove('is-dragging');
            drag = null;
        };
        document.addEventListener('pointerup', endDrag);
        document.addEventListener('pointercancel', endDrag);
        window.__wpaCropperBound = true;
    }

    if (!window.__wpaVlistClickBound) {
        const selectVlistBtn = (btn) => {
            const targetId = btn.getAttribute('data-wpa-target');
            const idx = btn.getAttribute('data-wpa-idx');
            if (!targetId || idx === null) return;
            const list = btn.closest('.wpa-vlist');
            if (list) {
                list.querySelectorAll('.wpa-vlist-item').forEach((el) => {
                    const active = el === btn;
                    el.classList.toggle('active', active);
                    el.setAttribute('aria-pressed', active ? 'true' : 'false');
                });
            }
            const host = document.getElementById(targetId);
            if (!host) return;
            const inp = host.querySelector('input, textarea');
            if (!inp) return;
            const payload = `${idx}:${Date.now()}`;
            const proto = inp.tagName === 'TEXTAREA'
                ? window.HTMLTextAreaElement.prototype
                : window.HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
            if (setter) {
                setter.call(inp, payload);
            } else {
                inp.value = payload;
            }
            inp.dispatchEvent(new Event('input', { bubbles: true }));
            inp.dispatchEvent(new Event('change', { bubbles: true }));
        };

        document.addEventListener('click', (ev) => {
            const btn = ev.target && ev.target.closest
                ? ev.target.closest('.wpa-vlist-item[data-wpa-target][data-wpa-idx]')
                : null;
            if (!btn) return;
            selectVlistBtn(btn);
        });

        document.addEventListener('keydown', (ev) => {
            // ArrowUp / ArrowDown navigation inside vertical image list
            const vItem = ev.target && ev.target.closest
                ? ev.target.closest('.wpa-vlist-item[data-wpa-target][data-wpa-idx]')
                : null;
            if (vItem && (ev.key === 'ArrowDown' || ev.key === 'ArrowUp')) {
                const list = vItem.closest('.wpa-vlist');
                if (list) {
                    const items = Array.from(list.querySelectorAll('.wpa-vlist-item'));
                    const pos = items.indexOf(vItem);
                    const nextPos = ev.key === 'ArrowDown' ? pos + 1 : pos - 1;
                    if (nextPos >= 0 && nextPos < items.length) {
                        ev.preventDefault();
                        items[nextPos].focus();
                        selectVlistBtn(items[nextPos]);
                    }
                }
                return;
            }
            // Esc cancels any open inline confirmation dialog
            if (ev.key === 'Escape') {
                const cancelBtn = Array.from(document.querySelectorAll('.wpa-confirm-cancel')).find(
                    (el) => el.offsetParent !== null
                );
                if (cancelBtn) {
                    ev.preventDefault();
                    cancelBtn.click();
                }
                return;
            }
            // Cmd/Ctrl+Enter triggers primary shortcut submit button in the active tab
            if ((ev.metaKey || ev.ctrlKey) && ev.key === 'Enter') {
                const submitBtn = Array.from(document.querySelectorAll('.wpa-shortcut-submit')).find(
                    (el) => el.offsetParent !== null
                );
                if (submitBtn) {
                    ev.preventDefault();
                    submitBtn.click();
                }
            }
        });

        window.__wpaVlistClickBound = true;
    }

    if (!window.__wpaDropzoneObserver) {
        const obs = new MutationObserver((mutations) => {
            for (const m of mutations) {
                if (m.type !== 'childList') continue;
                const hostZone = m.target && m.target.closest ? m.target.closest(ZONE_SEL) : null;
                if (hostZone) localizeZone(hostZone);
                m.addedNodes.forEach((node) => {
                    if (node.nodeType === 1) {
                        localizeAll(node);
                        initCroppers(node);
                    }
                });
            }
            if (!window.__wpaHeaderResizeObserver) syncHeaderHeight();
        });
        obs.observe(document.body, { childList: true, subtree: true });
        window.__wpaDropzoneObserver = obs;
    }
}
"""


def build_theme() -> gr.Theme:
    """Build refined Gradio theme (cool alabaster canvas, crisp white cards, Vietnamese-first typography)."""
    theme = gr.themes.Default(
        primary_hue=gr.themes.colors.indigo,
        secondary_hue=gr.themes.colors.slate,
        neutral_hue=gr.themes.colors.slate,
        spacing_size="sm",
        radius_size="md",
        text_size="sm",
        font=(
            "Be Vietnam Pro",
            "system-ui",
            "-apple-system",
            "BlinkMacSystemFont",
            "Segoe UI",
            "sans-serif",
        ),
        font_mono=(
            "JetBrains Mono",
            "ui-monospace",
            "SF Mono",
            "Menlo",
            "Consolas",
            "monospace",
        ),
    )
    return theme.set(
        body_background_fill="#f3f4f8",
        body_text_color="#0f172a",
        body_text_color_subdued="#475569",
        background_fill_primary="#ffffff",
        background_fill_secondary="#f8fafc",
        border_color_primary="#e2e6ef",
        border_color_accent="#4f46e5",
        block_background_fill="#ffffff",
        block_border_color="#e2e6ef",
        block_border_width="1px",
        block_radius="10px",
        block_shadow="0 1px 2px rgba(15, 23, 42, 0.04)",
        block_label_background_fill="transparent",
        block_label_border_width="0px",
        block_label_text_color="#334155",
        block_label_text_weight="600",
        block_title_text_color="#0f172a",
        block_title_text_weight="600",
        panel_background_fill="#ffffff",
        panel_border_color="#e2e6ef",
        panel_border_width="1px",
        input_background_fill="#ffffff",
        input_border_color="#cbd5e1",
        input_border_color_focus="#4f46e5",
        input_placeholder_color="#64748b",
        input_radius="7px",
        input_shadow="0 1px 2px rgba(15, 23, 42, 0.03)",
        input_shadow_focus="0 0 0 3px rgba(79, 70, 229, 0.14)",
        button_primary_background_fill="#4f46e5",
        button_primary_background_fill_hover="#4338ca",
        button_primary_text_color="#ffffff",
        button_primary_border_color="#4f46e5",
        button_secondary_background_fill="#ffffff",
        button_secondary_background_fill_hover="#f8fafc",
        button_secondary_text_color="#1e293b",
        button_secondary_border_color="#cbd5e1",
        button_cancel_background_fill="#fff1f2",
        button_cancel_background_fill_hover="#ffe4e6",
        button_cancel_text_color="#be123c",
        button_cancel_border_color="#fecdd3",
        button_large_radius="7px",
        button_small_radius="7px",
        table_border_color="#e2e6ef",
        table_even_background_fill="#ffffff",
        table_odd_background_fill="#f8fafc",
        table_row_focus="rgba(79, 70, 229, 0.07)",
        link_text_color="#4f46e5",
        link_text_color_hover="#3730a3",
        checkbox_background_color="#ffffff",
        checkbox_background_color_selected="#4f46e5",
        checkbox_border_color="#cbd5e1",
        checkbox_border_color_selected="#4f46e5",
        slider_color="#4f46e5",
    )


def build_header_html(version: str = "") -> str:
    """Render high-contrast midnight brand bar with semantic <header> and <h1>."""
    ver_html = (
        f'<span class="wpa-version-pill">v{escape(version.strip())}</span>'
        if version and version.strip()
        else ""
    )
    brand_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true">'
        '<rect x="3" y="3" width="18" height="18" rx="3"/>'
        '<path d="M6.8 8.4 9.4 16 12 10 14.6 16 17.2 8.4"/>'
        "</svg>"
    )
    return (
        '<header class="wpa-topbar">'
        '<div class="wpa-brand">'
        f'<span class="wpa-brand-mark" aria-hidden="true">{brand_svg}</span>'
        '<h1 class="wpa-brand-title">WordPress <em>Agent</em></h1>'
        f"{ver_html}"
        "</div>"
        "</header>"
    )


CUSTOM_CSS: str = """
/* === Refined Editorial & Media Workbench Palette Tokens (WCAG AA >= 4.5:1) === */
:root {
  --paper: #f3f4f8;
  --paper2: #e9ecf3;
  --surface-subtle: #f8fafc;
  --card: #ffffff;
  --ink: #0f172a;
  --ink2: #334155;
  --muted: #475569;
  --soft: #64748b;
  --rule: #e2e6ef;
  --border-strong: #cbd5e1;
  --shadow-card: 0 1px 2px rgba(15, 23, 42, 0.04);
  --shadow-float: 0 10px 28px rgba(15, 23, 42, 0.10), 0 1px 3px rgba(15, 23, 42, 0.06);

  /* Primary CTA & Accent */
  --cta: #4f46e5;
  --cta-hover: #4338ca;
  --accent: #4f46e5;
  --accent-hover: #4338ca;
  --accent-soft: #eef2ff;
  --accent-t: rgba(79, 70, 229, 0.10);
  --accent-bd: #c7d2fe;

  /* Semantic Accents (AA-verified on light tinted surfaces) */
  --real: #047857;
  --real-t: #ecfdf5;
  --real-bd: #a7f3d0;
  --jev: #0369a1;
  --jev-t: #f0f9ff;
  --jev-bd: #bae6fd;
  --amber: #b45309;
  --amber-t: #fffbeb;
  --amber-bd: #fde68a;
  --err: #e11d48;
  --err-strong: #be123c;
  --err-bg: #fff1f2;
  --err-bg-hover: #ffe4e6;
  --err-bd: #fecdd3;
  --link: #4338ca;

  /* Typography (Vietnamese-first sans + crisp mono for data/code only) */
  --sans: "Be Vietnam Pro", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --mono: "JetBrains Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --font-mono: var(--mono);

  /* Backward-compatible semantic aliases */
  --wpa-surface: var(--paper);
  --wpa-card: var(--card);
  --wpa-border: var(--rule);
  --wpa-border-strong: var(--border-strong);
  --wpa-text: var(--ink);
  --wpa-muted: var(--muted);
  --wpa-accent: var(--accent);
  --wpa-accent-hover: var(--accent-hover);
  --wpa-accent-soft: var(--accent-soft);
  --wpa-ok-bg: var(--real-t);
  --wpa-ok-fg: var(--real);
  --wpa-ok-bd: var(--real-bd);
  --wpa-warn-bg: var(--amber-t);
  --wpa-warn-fg: #92400e;
  --wpa-warn-bd: var(--amber-bd);
  --wpa-err-bg: var(--err-bg);
  --wpa-err-fg: var(--err-strong);
  --wpa-err-bd: var(--err-bd);
}

html, body {
  background-color: var(--paper) !important;
  color: var(--ink) !important;
  font-family: var(--sans) !important;
  -webkit-font-smoothing: antialiased;
  overflow-x: clip !important;
}

/* === Browser Surfaces, Caret, Selection & Focus Rings === */
::selection {
  background: rgba(79, 70, 229, 0.16);
  color: var(--ink);
}

input, textarea, select {
  caret-color: var(--accent);
}

input::placeholder,
textarea::placeholder {
  color: #64748b !important;
  opacity: 1 !important;
}

.gradio-container a {
  color: var(--link);
  text-underline-offset: 3px;
}

button:focus-visible,
a:focus-visible,
input:focus-visible,
textarea:focus-visible,
select:focus-visible,
[role="tab"]:focus-visible,
.wpa-vlist-item:focus-visible {
  outline: 2px solid var(--accent) !important;
  outline-offset: 2px !important;
}

::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

::-webkit-scrollbar-track {
  background: transparent;
}

::-webkit-scrollbar-thumb {
  background: #cbd5e1;
  border-radius: 999px;
}

::-webkit-scrollbar-thumb:hover {
  background: #94a3b8;
}

code, pre, .mono {
  font-family: var(--mono);
}

/* === Clean Cool Alabaster Canvas (sticky-safe overflow — NEVER bare .wrap) === */
gradio-app,
.gradio-container,
.gradio-container > .main,
.gradio-container > .main > .wrap,
.gradio-container > .main > .wrap > .contain,
.gradio-container .tabs,
.gradio-container .tabitem,
.gradio-container .gap,
.gradio-container .column,
.gradio-container .gradio-column,
.wpa-main-tabs,
.wpa-main-tabs > .tab-wrapper {
  overflow-x: clip !important;
  overflow-y: visible !important;
}

.gradio-container {
  width: 100% !important;
  max-width: 1440px !important;
  margin: 0 auto !important;
  padding: 10px 18px 20px !important;
  background-color: var(--paper) !important;
  background-image: none !important;
  color: var(--ink) !important;
  box-sizing: border-box !important;
}

/* Prevent floating sticky bottom bar from occluding tab content */
.gradio-container .tabitem:has(.wpa-sticky-bar) {
  padding-bottom: 84px !important;
}

/* === Gradio ImageSlider Pixel-Perfect Alignment Protection === */
.slider-wrap,
.slider-wrap .wrap,
.gradio-imageslider .wrap {
  overflow: hidden !important;
  position: relative !important;
}

.slider-wrap .content,
.gradio-imageslider .slider-wrap .content {
  position: relative !important;
  width: 100% !important;
  height: 100% !important;
}

.slider-wrap .image-container,
.gradio-imageslider .image-container {
  width: 100% !important;
  height: 100% !important;
  position: relative !important;
}

.slider-wrap img.preview,
.slider-wrap img.fixed,
.gradio-imageslider img {
  position: absolute !important;
  inset: 0 !important;
  width: 100% !important;
  height: 100% !important;
  max-width: 100% !important;
  max-height: 100% !important;
  object-fit: contain !important;
  margin: 0 !important;
}

.gradio-container .contain,
.gradio-container > .main > .wrap > .contain,
.gradio-container .tabs,
.gradio-container .tab-wrapper,
.gradio-container .tabitem {
  width: 100% !important;
  max-width: 100% !important;
  box-sizing: border-box !important;
}

footer, .built-with, a.built-with {
  display: none !important;
}

/* === Deep Midnight Sticky Top Header Bar === */
.wpa-header-row {
  position: sticky !important;
  top: 0 !important;
  z-index: 140 !important;
  align-items: center !important;
  background: #0f172a !important;
  border: 1px solid #1e293b !important;
  border-radius: 10px !important;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.14), 0 1px 2px rgba(15, 23, 42, 0.10) !important;
  padding: 6px 14px !important;
  margin-bottom: 6px !important;
  min-height: 48px;
}

.wpa-header-row > div {
  display: flex !important;
  flex-direction: column;
  justify-content: center !important;
}

.wpa-header-row .block,
.wpa-header-row .html-container,
.wpa-header-row .form {
  padding: 0 !important;
  margin: 0 !important;
  min-height: 0 !important;
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
}

.wpa-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 32px;
}

.wpa-brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

/* Crisp offset shadow — zero decorative glow halo */
.wpa-brand-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: #4f46e5;
  border: 1px solid rgba(165, 180, 252, 0.35);
  box-shadow: 0 2px 4px rgba(2, 6, 23, 0.35);
  color: #ffffff;
  flex-shrink: 0;
  position: relative;
}

.wpa-brand-title {
  margin: 0 !important;
  padding: 0 !important;
  font-family: var(--sans);
  font-size: 19px;
  font-weight: 700;
  line-height: 1.15;
  letter-spacing: -0.025em;
  color: #ffffff;
}

.wpa-brand-title em {
  font-style: normal;
  font-weight: 600;
  color: #a5b4fc;
}

.wpa-version-pill {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: 6px;
  background: #1e293b;
  border: 1px solid #334155;
  color: #cbd5e1;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  font-family: var(--mono);
  line-height: 1;
}

/* Dark-surface Shutdown Controls inside Midnight Header */
.wpa-header-row .wpa-shutdown-row {
  display: flex !important;
  flex-direction: row !important;
  flex-wrap: nowrap !important;
  justify-content: flex-end !important;
  align-items: center !important;
  gap: 8px !important;
  margin: 0 !important;
  padding: 0 !important;
}

.wpa-header-row .wpa-shutdown-row button.stop,
.wpa-header-row .wpa-shutdown-row .gradio-button.stop {
  background: rgba(244, 63, 94, 0.14) !important;
  color: #fda4af !important;
  border: 1px solid rgba(244, 63, 94, 0.35) !important;
  box-shadow: none !important;
  height: 32px !important;
  min-height: 32px !important;
  padding: 0 12px !important;
  font-size: 12.5px !important;
  font-weight: 600 !important;
}

.wpa-header-row .wpa-shutdown-row button.stop:hover,
.wpa-header-row .wpa-shutdown-row .gradio-button.stop:hover {
  background: rgba(244, 63, 94, 0.24) !important;
  border-color: rgba(251, 113, 133, 0.55) !important;
  color: #ffe4e6 !important;
}

.wpa-header-row .wpa-shutdown-row button.stop img.button-icon,
.wpa-header-row .wpa-shutdown-row button.stop img {
  filter: brightness(0) saturate(100%) invert(81%) sepia(29%) saturate(1372%) hue-rotate(307deg) brightness(102%) contrast(98%) !important;
}

.wpa-header-row .wpa-shutdown-row button.stop:hover img.button-icon,
.wpa-header-row .wpa-shutdown-row button.stop:hover img {
  filter: brightness(0) invert(1) !important;
}

.wpa-header-row .wpa-shutdown-row button.secondary,
.wpa-header-row .wpa-shutdown-row .gradio-button.secondary {
  background: rgba(148, 163, 184, 0.14) !important;
  color: #e2e8f0 !important;
  border: 1px solid rgba(148, 163, 184, 0.30) !important;
  box-shadow: none !important;
  height: 32px !important;
  min-height: 32px !important;
  padding: 0 11px !important;
  font-size: 12.5px !important;
}

.wpa-header-row .wpa-shutdown-row button.secondary:hover,
.wpa-header-row .wpa-shutdown-row .gradio-button.secondary:hover {
  background: rgba(148, 163, 184, 0.24) !important;
  border-color: rgba(203, 213, 225, 0.45) !important;
  color: #ffffff !important;
}

.wpa-header-row .wpa-shutdown-row button.secondary img.button-icon,
.wpa-header-row .wpa-shutdown-row button.secondary img {
  filter: brightness(0) invert(0.92) !important;
  opacity: 0.95 !important;
}

.wpa-header-row .prose,
.wpa-header-row .md,
.wpa-header-row .prose p {
  color: #fda4af !important;
  font-size: 12px !important;
  text-align: right;
  margin: 2px 0 0 !important;
}

/* === Main Tab Bar (sticky flush below header) === */
.tabs > .tab-nav,
div.tab-nav,
.tab-wrapper > .tab-container[role="tablist"],
.tab-container[role="tablist"] {
  border-bottom: 1px solid var(--rule) !important;
  background: transparent !important;
  gap: 4px !important;
  padding: 0 2px !important;
  margin-bottom: 8px !important;
  width: 100% !important;
}

.wpa-main-tabs > .tab-wrapper,
.wpa-main-tabs > .tab-nav,
.gradio-container > div > .tabs > .tab-wrapper,
.gradio-container .contain > .tabs > .tab-wrapper {
  position: sticky !important;
  top: var(--wpa-header-h, 54px) !important;
  z-index: 130 !important;
  background: rgba(243, 244, 248, 0.96) !important;
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  padding: 2px 2px 0 !important;
  margin-bottom: 8px !important;
}

.wpa-main-tabs > .tab-wrapper > .tab-container[role="tablist"] {
  margin-bottom: 0 !important;
  background: transparent !important;
}

.tabs > .tab-nav > button,
div.tab-nav > button,
.tab-wrapper > .tab-container[role="tablist"] > button[role="tab"],
.tab-container[role="tablist"] > button[role="tab"] {
  background: transparent !important;
  border: none !important;
  border-bottom: 2.5px solid transparent !important;
  border-radius: 0 !important;
  padding: 9px 15px !important;
  color: #475569 !important;
  font-family: var(--sans) !important;
  font-weight: 500 !important;
  font-size: 13.5px !important;
  letter-spacing: -0.005em !important;
  margin-bottom: -1px !important;
  white-space: nowrap !important;
  transition: color 0.15s ease, border-color 0.15s ease, background-color 0.15s ease !important;
}

.tab-container[role="tablist"] > button[role="tab"]::after {
  display: none !important;
}

.tabs > .tab-nav > button:hover,
div.tab-nav > button:hover,
.tab-wrapper > .tab-container[role="tablist"] > button[role="tab"]:hover,
.tab-container[role="tablist"] > button[role="tab"]:hover {
  color: var(--ink) !important;
  border-bottom-color: var(--border-strong) !important;
}

.tabs > .tab-nav > button.selected,
div.tab-nav > button.selected,
.tab-wrapper > .tab-container[role="tablist"] > button[role="tab"][aria-selected="true"],
.tab-container[role="tablist"] > button[role="tab"][aria-selected="true"] {
  color: var(--accent) !important;
  border-bottom: 2.5px solid var(--accent) !important;
  font-weight: 600 !important;
  background: transparent !important;
}

/* === Nested Sub-Tabs (soft indigo pills inside tabs) === */
.tabitem .tabs > .tab-wrapper,
.tabitem .tabs > .tab-nav,
.tabitem div.tab-nav,
.tabitem .tab-wrapper > .tab-container[role="tablist"],
.tabitem .tab-container[role="tablist"] {
  position: static !important;
  top: auto !important;
  z-index: auto !important;
  backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important;
  background: transparent !important;
}

.tabitem .tabs > .tab-nav,
.tabitem div.tab-nav,
.tabitem .tab-wrapper > .tab-container[role="tablist"],
.tabitem .tab-container[role="tablist"] {
  border-bottom: 1px solid var(--rule) !important;
  gap: 6px !important;
  padding: 0 0 6px !important;
  margin-bottom: 8px !important;
}

.tabitem .tabs > .tab-nav > button,
.tabitem div.tab-nav > button,
.tabitem .tab-wrapper > .tab-container[role="tablist"] > button[role="tab"],
.tabitem .tab-container[role="tablist"] > button[role="tab"] {
  padding: 6px 12px !important;
  font-size: 12.5px !important;
  font-weight: 500 !important;
  border-radius: 7px !important;
  border: 1px solid transparent !important;
  border-bottom: 1px solid transparent !important;
  margin-bottom: 0 !important;
  color: #475569 !important;
  background: transparent !important;
}

.tabitem .tabs > .tab-nav > button:hover,
.tabitem div.tab-nav > button:hover,
.tabitem .tab-wrapper > .tab-container[role="tablist"] > button[role="tab"]:hover,
.tabitem .tab-container[role="tablist"] > button[role="tab"]:hover {
  color: var(--ink) !important;
  background: var(--paper2) !important;
}

.tabitem .tabs > .tab-nav > button.selected,
.tabitem div.tab-nav > button.selected,
.tabitem .tab-wrapper > .tab-container[role="tablist"] > button[role="tab"][aria-selected="true"],
.tabitem .tab-container[role="tablist"] > button[role="tab"][aria-selected="true"] {
  color: var(--accent) !important;
  background: var(--accent-soft) !important;
  border: 1px solid var(--accent-bd) !important;
  border-bottom: 1px solid var(--accent-bd) !important;
  font-weight: 600 !important;
  box-shadow: 0 1px 2px rgba(79, 70, 229, 0.08) !important;
}

.tabitem {
  border: none !important;
  background: transparent !important;
  padding: 0 !important;
}

/* === GLOBAL Button Layout & Crisp Variants === */
button.lg,
button.sm,
a.lg,
a.sm,
.gradio-button {
  display: inline-flex !important;
  flex-direction: row !important;
  flex-wrap: nowrap !important;
  align-items: center !important;
  justify-content: center !important;
  gap: 7px !important;
  white-space: nowrap !important;
  line-height: 1 !important;
  height: 36px !important;
  min-height: 36px !important;
  padding: 0 14px !important;
  font-family: var(--sans) !important;
  font-size: 13px !important;
  font-weight: 500 !important;
  border-radius: 7px !important;
  cursor: pointer;
  transition: background-color 0.14s ease, border-color 0.14s ease, box-shadow 0.14s ease, transform 0.08s ease !important;
}

button.sm,
a.sm,
.gradio-button.sm {
  height: 32px !important;
  min-height: 32px !important;
  padding: 0 11px !important;
  font-size: 12.5px !important;
}

button.lg:active,
button.sm:active,
a.lg:active,
a.sm:active,
.gradio-button:active {
  transform: translateY(0.5px);
}

button.primary,
a.primary,
.gradio-button.primary {
  background: var(--cta) !important;
  border: 1px solid var(--cta) !important;
  color: #ffffff !important;
  font-weight: 600 !important;
  box-shadow: 0 1px 2px rgba(79, 70, 229, 0.25) !important;
}

button.primary:hover,
a.primary:hover,
.gradio-button.primary:hover {
  background: var(--cta-hover) !important;
  border-color: var(--cta-hover) !important;
  box-shadow: 0 2px 6px rgba(79, 70, 229, 0.30) !important;
}

button.secondary,
a.secondary,
.gradio-button.secondary {
  background: #ffffff !important;
  border: 1px solid #cbd5e1 !important;
  color: #1e293b !important;
  font-weight: 500 !important;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04) !important;
}

button.secondary:hover,
a.secondary:hover,
.gradio-button.secondary:hover {
  background: #f8fafc !important;
  border-color: #94a3b8 !important;
  color: #0f172a !important;
}

button.stop,
a.stop,
.gradio-button.stop {
  background: var(--err-bg) !important;
  border: 1px solid var(--err-bd) !important;
  color: var(--err-strong) !important;
  font-weight: 600 !important;
  box-shadow: none !important;
}

button.stop:hover,
a.stop:hover,
.gradio-button.stop:hover {
  background: var(--err-bg-hover) !important;
  border-color: #fda4af !important;
  color: #9f1239 !important;
}

/* === Button Icon Sizing & Contrast === */
button img.button-icon,
a img.button-icon,
a.lg img.button-icon,
a.sm img.button-icon,
.gradio-button img,
.gradio-button img.button-icon {
  width: 15px !important;
  height: 15px !important;
  min-width: 15px !important;
  max-width: 15px !important;
  margin: 0 !important;
  padding: 0 !important;
  flex-shrink: 0 !important;
  display: inline-block !important;
  object-fit: contain !important;
}

button.primary img.button-icon,
button.primary img,
a.primary img.button-icon,
a.primary img,
.primary img.button-icon {
  filter: brightness(0) invert(1);
}

button.stop img.button-icon,
button.stop img,
a.stop img.button-icon,
a.stop img {
  filter: brightness(0) saturate(100%) invert(18%) sepia(83%) saturate(3825%) hue-rotate(338deg) brightness(86%) contrast(98%);
}

button.secondary img.button-icon,
button.secondary img,
a.secondary img.button-icon,
a.secondary img {
  filter: brightness(0) saturate(100%) invert(24%) sepia(18%) saturate(850%) hue-rotate(176deg) brightness(95%) contrast(90%);
  opacity: 0.88;
}

/* === Section Headers (Semantic h2) === */
.wpa-sec-hdr {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 6px 0 8px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--rule);
}

.wpa-sec-row {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  color: var(--ink);
}

.wpa-sec-ico, .wpa-ico {
  display: inline-block;
  vertical-align: -2px;
  flex-shrink: 0;
  color: var(--accent);
}

.wpa-sec-title {
  margin: 0 !important;
  padding: 0 !important;
  font-family: var(--sans);
  font-size: 15px;
  font-weight: 600;
  letter-spacing: -0.015em;
  line-height: 1.3;
  color: var(--ink);
}

.wpa-sec-sub {
  font-size: 12px;
  color: var(--muted);
}

/* === Before / After Image Compare Header === */
.wpa-compare-hdr {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 4px 2px 6px;
  font-family: var(--mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted);
}

/* === KPI Stat Cards Grid (Restrained Full-Border Cards — ZERO top-bar accents) === */
.wpa-kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 10px;
  margin: 2px 0 10px;
}

.wpa-kpi-card {
  background: var(--card);
  border: 1px solid var(--rule);
  border-radius: 10px;
  box-shadow: var(--shadow-card);
  padding: 12px 14px 11px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.wpa-kpi-card:hover {
  border-color: var(--border-strong);
  box-shadow: 0 3px 10px rgba(15, 23, 42, 0.06);
}

/* Highlight actionable failure card only when errors > 0 */
.wpa-kpi-err-active {
  background: #fff8f8;
  border-color: var(--err-bd);
}

.wpa-kpi-err-active .wpa-kpi-value {
  color: var(--err-strong);
}

.wpa-kpi-head,
.wpa-kpi-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.wpa-kpi-icon {
  width: 32px;
  height: 32px;
  min-width: 32px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background: #f1f5f9;
  color: #334155;
  border: 1px solid #e2e8f0;
}

.wpa-kpi-icon svg,
.wpa-kpi-icon .wpa-ico {
  color: currentColor;
}

.wpa-kpi-icon-indigo {
  background: #eef2ff;
  color: #4338ca;
  border-color: #c7d2fe;
}

.wpa-kpi-icon-emerald {
  background: #ecfdf5;
  color: #047857;
  border-color: #a7f3d0;
}

.wpa-kpi-icon-sky {
  background: #f0f9ff;
  color: #0369a1;
  border-color: #bae6fd;
}

.wpa-kpi-icon-rose {
  background: #fff1f2;
  color: #be123c;
  border-color: #fecdd3;
}

.wpa-kpi-icon-slate {
  background: #f1f5f9;
  color: #475569;
  border-color: #cbd5e1;
}

.wpa-kpi-icon-amber {
  background: #fffbeb;
  color: #92400e;
  border-color: #fde68a;
}

.wpa-kpi-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--sans);
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--muted);
}

.wpa-kpi-label .wpa-ico {
  color: currentColor;
}

.wpa-kpi-value {
  font-family: var(--sans);
  font-size: 27px;
  font-weight: 700;
  line-height: 1.1;
  letter-spacing: -0.03em;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
}

.wpa-kpi-sub {
  font-family: var(--mono);
  font-size: 11px;
  color: var(--muted);
  letter-spacing: 0.01em;
}

/* === Cards, Panels, Editorial Canvas & Empty States === */
.wpa-card, .wpa-panel, .wpa-card-ink {
  background: var(--card);
  border: 1px solid var(--rule);
  border-radius: 10px;
  box-shadow: var(--shadow-card);
  padding: 12px 14px;
}

.wpa-empty {
  padding: 16px;
  border: 1px dashed var(--border-strong);
  border-radius: 10px;
  background: var(--card);
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.wpa-editorial-empty {
  background: var(--card);
  border: 1px solid var(--rule);
  border-radius: 10px;
  padding: 28px 28px 24px;
  min-height: 360px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 16px;
  box-shadow: var(--shadow-card);
}

.wpa-editorial-empty-head {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--ink);
  font-size: 16px;
  font-weight: 600;
  letter-spacing: -0.015em;
}

.wpa-editorial-empty-desc {
  margin: 0;
  color: var(--muted);
  font-size: 13.5px;
  line-height: 1.55;
  max-width: 62ch;
}

.wpa-editorial-steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-top: 4px;
}

.wpa-editorial-step {
  background: var(--surface-subtle);
  border: 1px solid var(--rule);
  border-radius: 8px;
  padding: 12px 13px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.wpa-editorial-step strong {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}

.wpa-editorial-step span {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.45;
}

.wpa-editorial-sheet {
  background: var(--card);
  border: 1px solid var(--rule);
  border-radius: 10px;
  padding: 18px 22px;
  box-shadow: var(--shadow-card);
  line-height: 1.65;
}

.wpa-editorial-sheet > * {
  max-width: 72ch;
}

/* === Inline 2-Step Confirmation Strip === */
.wpa-confirm-inline {
  display: inline-flex !important;
  flex-direction: row !important;
  flex-wrap: wrap !important;
  align-items: center !important;
  gap: 6px !important;
  padding: 4px 8px !important;
  border-radius: 8px !important;
  background: var(--err-bg) !important;
  border: 1px solid var(--err-bd) !important;
  margin: 0 !important;
}

.wpa-confirm-inline > button,
.wpa-confirm-inline .gradio-button {
  flex: 0 0 auto !important;
  width: auto !important;
  min-width: fit-content !important;
}

.wpa-confirm-inline .block,
.wpa-confirm-inline .html-container {
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0 !important;
  margin: 0 !important;
}

.wpa-confirm-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--err-strong);
  padding: 0 4px;
  white-space: nowrap;
}

/* === Always-Visible Create Tab Feedback & Publish Mode Pill === */
.wpa-create-feedback {
  background: var(--card) !important;
  border: 1px solid var(--rule) !important;
  border-radius: 10px !important;
  padding: 10px 14px !important;
  margin-top: 8px !important;
  box-shadow: var(--shadow-card) !important;
}

.wpa-create-feedback:not(:has(.prose :is(p, ul, ol, table, h1, h2, h3, h4))) {
  display: none !important;
}

.wpa-inline-select-row {
  align-items: flex-end !important;
  gap: 8px !important;
}

.wpa-create-feedback .block,
.wpa-create-feedback .prose,
.wpa-create-feedback .md {
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0 !important;
}

.wpa-publish-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 7px;
  background: var(--surface-subtle);
  border: 1px solid var(--rule);
  font-size: 12px;
  font-weight: 500;
  color: var(--ink2);
  white-space: nowrap;
}

.wpa-publish-pill strong {
  color: var(--ink);
  font-weight: 600;
}

.wpa-publish-pill-live {
  background: var(--amber-t);
  border-color: var(--amber-bd);
  color: var(--wpa-warn-fg);
}

.wpa-publish-pill-live strong {
  color: var(--wpa-warn-fg);
}

/* === Crisp Semantic Status Badges (AA-verified) === */
.wpa-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 6px;
  font-family: var(--sans);
  font-variant-numeric: tabular-nums;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0;
  line-height: 1.3;
  border: 1px solid var(--rule);
  white-space: nowrap;
}

.wpa-badge-ico {
  flex-shrink: 0;
}

.wpa-badge-ok {
  background: var(--real-t);
  color: var(--real);
  border-color: var(--real-bd);
}

.wpa-badge-warn {
  background: var(--amber-t);
  color: var(--wpa-warn-fg);
  border-color: var(--amber-bd);
}

.wpa-badge-err {
  background: var(--err-bg);
  color: var(--err-strong);
  border-color: var(--err-bd);
}

.wpa-badge-info {
  background: var(--jev-t);
  color: var(--jev);
  border-color: var(--jev-bd);
}

.wpa-badge-neutral {
  background: var(--surface-subtle);
  color: var(--ink2);
  border-color: var(--rule);
}

/* === Template Variable Pills === */
.wpa-var-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  font-size: 12px;
  color: var(--muted);
}

.wpa-var-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--accent-soft);
  border: 1px solid var(--accent-bd);
  font-family: var(--mono);
  font-size: 11.5px;
  color: var(--accent);
  font-weight: 500;
}

/* === Studio Toolbar, Metadata & URL Pills === */
.wpa-studio-bar,
.wpa-toolbar-row,
.wpa-filter-actions {
  display: flex !important;
  flex-direction: row !important;
  align-items: center !important;
  gap: 8px !important;
  flex-wrap: wrap !important;
}

.wpa-studio-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  padding: 9px 13px;
  background: var(--card);
  border: 1px solid var(--rule);
  border-radius: 8px;
  box-shadow: var(--shadow-card);
  font-family: var(--mono);
  font-size: 12px;
  color: var(--ink);
}

.wpa-studio-meta-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.wpa-studio-meta-label {
  color: var(--muted);
  font-weight: 600;
  text-transform: uppercase;
  font-size: 11px;
  letter-spacing: 0.05em;
}

.wpa-url-pill {
  display: inline-block;
  font-family: var(--mono);
  font-size: 11.5px;
  padding: 3px 8px;
  background: var(--accent-soft);
  border: 1px solid var(--accent-bd);
  border-radius: 6px;
  color: var(--accent);
  word-break: break-all;
}

/* === Embedded Mini Image Editor & WordPress Image Strip === */
.wpa-mini-editor {
  background: transparent !important;
  border: none !important;
  border-radius: 0 !important;
  padding: 6px 2px 2px !important;
  margin-top: 2px !important;
  gap: 10px !important;
}

.wpa-mini-editor .wpa-studio-meta {
  border-color: var(--rule);
  background: var(--surface-subtle);
  box-shadow: none;
  font-size: 11.5px;
  padding: 7px 10px;
}

.wpa-wp-img-card {
  background: var(--card);
  border: 1px solid var(--rule);
  border-radius: 10px;
  box-shadow: var(--shadow-card);
  padding: 12px 14px !important;
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.wpa-wp-img-card:hover {
  border-color: var(--border-strong);
}

.wpa-wp-img-card img {
  border-radius: 7px;
  border: 1px solid var(--rule);
  background: var(--surface-subtle);
  object-fit: cover;
}

.wpa-wp-img-card .wpa-wp-img-role {
  display: inline-block;
  align-self: flex-start;
  font-family: var(--mono);
  font-size: 10.5px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  padding: 2px 8px;
  border-radius: 5px;
  border: 1px solid var(--accent-bd);
  color: var(--accent);
  background: var(--accent-soft);
}

/* === Eliminate Gradio Nested Cards & Cramped Group Padding === */
.gradio-container .column > .form,
.gradio-container .styler > .form,
.gradio-container .gr-group > .styler > .form,
.gradio-container .accordion .form,
.gradio-container .accordion .block,
.gradio-container .gradio-accordion .form,
.gradio-container .gradio-accordion .block,
.gradio-container .form > .block,
.gradio-container .form,
.wpa-tax-card .form,
.wpa-wp-img-card .form {
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0 !important;
}

.gradio-container .form {
  gap: 8px !important;
}

.wpa-tax-card {
  background: var(--card) !important;
  border: 1px solid var(--rule) !important;
  border-radius: 10px !important;
  box-shadow: var(--shadow-card) !important;
  padding: 12px 14px !important;
}

.wpa-tax-card > .styler,
.wpa-tax-card .block,
.wpa-wp-img-card > .styler,
.wpa-wp-img-card .block {
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0 !important;
}

/* Hide redundant picker dropdown whenever vertical image list is the visual selector */
.wpa-vlist-paired-picker {
  display: none !important;
}

/* Prevent dropdown text from touching caret triangle */
.gradio-container .gradio-dropdown input,
.gradio-container .gradio-dropdown .wrap-inner input {
  padding-right: 30px !important;
  text-overflow: ellipsis !important;
}

.gradio-container .gradio-dropdown .secondary-wrap {
  padding-right: 26px !important;
}

/* === Form Controls, Accordions, Tables & Links === */
.gradio-accordion,
.gradio-container .accordion {
  background: var(--card) !important;
  border: 1px solid var(--rule) !important;
  border-radius: 10px !important;
  box-shadow: var(--shadow-card) !important;
}

/* Force Dataframe cells & headers to crisp sans-serif (tabular numerals preserved) */
.gradio-container table,
.gradio-container table td,
.gradio-container table td span,
.gradio-container .table-wrap td,
.gradio-container .cell-wrap {
  font-family: var(--sans) !important;
  font-variant-numeric: tabular-nums;
}

.gradio-container table th {
  font-family: var(--sans) !important;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--ink2);
  background: var(--surface-subtle) !important;
}

/* Ensure inline table action links ("Mở", "Sửa") meet WCAG 2.2 >= 24x24px touch target */
.gradio-container table td a,
.gradio-container .table-wrap td a {
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  min-height: 24px !important;
  min-width: 28px !important;
  padding: 2px 6px !important;
  border-radius: 5px !important;
  font-weight: 600 !important;
}

.gradio-container table td a:hover,
.gradio-container .table-wrap td a:hover {
  background: var(--accent-soft) !important;
}

/* === Markdown Tables (.prose / .md): crisp borders, zero mid-word breaks === */
.gradio-container .prose,
.gradio-container .md {
  overflow-x: auto;
}

.gradio-container .prose table,
.gradio-container .md table {
  width: 100%;
  border-collapse: separate !important;
  border-spacing: 0 !important;
  border: 1px solid var(--rule) !important;
  border-radius: 10px !important;
  overflow: hidden;
  background: var(--card) !important;
  box-shadow: var(--shadow-card);
  font-size: 12.5px;
  margin: 4px 0 !important;
}

.gradio-container .prose th,
.gradio-container .prose td,
.gradio-container .md th,
.gradio-container .md td {
  border: none !important;
  border-bottom: 1px solid var(--rule) !important;
  border-right: 1px solid var(--rule) !important;
  padding: 9px 11px !important;
  text-align: left;
  vertical-align: middle;
  word-break: normal !important;
  overflow-wrap: break-word !important;
  color: var(--ink);
  font-family: var(--sans) !important;
}

.gradio-container .prose th:last-child,
.gradio-container .prose td:last-child,
.gradio-container .md th:last-child,
.gradio-container .md td:last-child {
  border-right: none !important;
}

.gradio-container .prose tbody tr:last-child td,
.gradio-container .md tbody tr:last-child td {
  border-bottom: none !important;
}

.gradio-container .prose th,
.gradio-container .md th {
  background: var(--surface-subtle) !important;
  color: var(--ink2) !important;
  font-family: var(--sans) !important;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap !important;
}

.gradio-container .prose td:first-child,
.gradio-container .md td:first-child {
  white-space: nowrap;
}

.gradio-container .prose tbody tr:nth-child(even) td,
.gradio-container .md tbody tr:nth-child(even) td {
  background: #f8fafc !important;
}

/* === Sticky Floating Bottom Action Bar & Auto-Fit Toolbar Buttons === */
.wpa-sticky-bar {
  position: sticky !important;
  bottom: 8px !important;
  z-index: 120 !important;
  isolation: isolate !important;
  display: flex !important;
  flex-direction: row !important;
  flex-wrap: wrap !important;
  align-items: center !important;
  justify-content: flex-start !important;
  gap: 8px !important;
  padding: 8px 12px !important;
  background: rgba(255, 255, 255, 0.98) !important;
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid #d5dbe6 !important;
  border-radius: 10px !important;
  box-shadow: var(--shadow-float) !important;
  margin-top: 8px !important;
}

/* Force buttons inside toolbars to auto-fit content */
.wpa-sticky-bar > button,
.wpa-sticky-bar > a,
.wpa-sticky-bar > .gradio-button,
.wpa-sticky-bar button.lg,
.wpa-sticky-bar button.sm,
.wpa-sticky-bar a.lg,
.wpa-sticky-bar a.sm,
.wpa-toolbar-row > button,
.wpa-toolbar-row > a,
.wpa-toolbar-row > .gradio-button,
.wpa-toolbar-row button.lg,
.wpa-toolbar-row button.sm,
.wpa-toolbar-row a.lg,
.wpa-toolbar-row a.sm,
.wpa-filter-actions > button,
.wpa-filter-actions > a,
.wpa-filter-actions > .gradio-button,
.wpa-filter-actions button.lg,
.wpa-filter-actions button.sm,
.wpa-filter-actions a.lg,
.wpa-filter-actions a.sm,
.wpa-studio-bar > button,
.wpa-studio-bar > a,
.wpa-studio-bar > .gradio-button,
.wpa-shutdown-row > button,
.wpa-shutdown-row > .gradio-button,
.wpa-shutdown-row button.lg,
.wpa-shutdown-row button.sm {
  flex: 0 0 auto !important;
  width: auto !important;
  min-width: fit-content !important;
}

.wpa-sticky-bar > a:has(> button),
.wpa-toolbar-row > a:has(> button),
.wpa-filter-actions > a:has(> button),
.wpa-studio-bar > a:has(> button) {
  flex: 0 0 auto !important;
  width: auto !important;
  min-width: fit-content !important;
  display: inline-flex !important;
  text-decoration: none !important;
}

.wpa-sticky-bar > .gradio-html,
.wpa-sticky-bar > .block.gradio-html {
  flex: 0 1 auto !important;
  width: auto !important;
  min-width: 0 !important;
  margin-left: auto !important;
  display: flex !important;
  align-items: center !important;
}

.wpa-sticky-bar > .wpa-inline-status {
  flex: 1 1 220px !important;
  min-width: 180px !important;
}

/* === Sticky Dark Bulk Bar === */
.wpa-sticky-bulk {
  position: sticky !important;
  bottom: 12px !important;
  z-index: 121 !important;
  background: #0f172a !important;
  color: #f8fafc !important;
  border: 1px solid #1e293b !important;
  border-radius: 10px !important;
  padding: 10px 14px !important;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.24) !important;
  margin-top: 10px !important;
  align-items: center !important;
  gap: 8px !important;
}

.wpa-sticky-bulk label,
.wpa-sticky-bulk .prose,
.wpa-sticky-bulk .md,
.wpa-sticky-bulk span {
  color: #e2e8f0 !important;
}

.wpa-sticky-bulk input,
.wpa-sticky-bulk select,
.wpa-sticky-bulk textarea {
  background: #ffffff !important;
  color: var(--ink) !important;
}

.wpa-sticky-bulk button.primary,
.wpa-sticky-bulk .gradio-button.primary {
  background: var(--cta) !important;
  border-color: var(--cta) !important;
  color: #ffffff !important;
}

.wpa-sticky-bulk button.primary:hover,
.wpa-sticky-bulk .gradio-button.primary:hover {
  background: #6366f1 !important;
  border-color: #6366f1 !important;
}

/* === Filter Bar & Date Range Bar (Flat Single-Card Surface) === */
.wpa-filter-bar,
.wpa-date-bar {
  background: var(--card) !important;
  border: 1px solid var(--rule) !important;
  border-radius: 10px !important;
  box-shadow: var(--shadow-card) !important;
  padding: 8px 12px !important;
  margin-bottom: 8px !important;
  align-items: flex-end !important;
  gap: 10px !important;
}

.wpa-filter-bar .block,
.wpa-date-bar .block,
.wpa-sticky-bar .block,
.wpa-sticky-bar > .form,
.wpa-sticky-bar .wpa-inline-status {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  padding: 0 !important;
}

.wpa-filter-bar > .form,
.wpa-filter-bar .form,
.wpa-date-bar > .form,
.wpa-date-bar .form {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
  padding: 0 !important;
  gap: 10px !important;
  align-items: flex-end !important;
  overflow: visible !important;
}

.wpa-filter-bar > button,
.wpa-filter-bar button.lg,
.wpa-filter-bar button.sm,
.wpa-filter-bar .gradio-button,
.wpa-date-bar > button,
.wpa-date-bar button.lg,
.wpa-date-bar button.sm,
.wpa-date-bar .gradio-button {
  flex: 0 0 auto !important;
  width: auto !important;
  min-width: fit-content !important;
}

.wpa-filter-bar .gradio-checkbox,
.wpa-date-bar .gradio-checkbox,
.wpa-adv-filter-row .gradio-checkbox {
  min-height: 36px !important;
  display: flex !important;
  align-items: center !important;
  flex: 0 0 auto !important;
  width: auto !important;
  min-width: max-content !important;
}

.wpa-filter-bar .gradio-checkbox label,
.wpa-filter-bar .gradio-checkbox span,
.wpa-date-bar .gradio-checkbox label,
.wpa-date-bar .gradio-checkbox span,
.wpa-adv-filter-row .gradio-checkbox label,
.wpa-adv-filter-row .gradio-checkbox span {
  white-space: nowrap !important;
  flex-shrink: 0 !important;
}

.wpa-filter-meta {
  display: flex !important;
  align-items: center !important;
  justify-content: flex-end !important;
  gap: 6px;
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0 !important;
  margin: 0 !important;
  white-space: nowrap;
}

/* === Sync / Conflict / Page-Builder Banners === */
.wpa-sync-banner,
.wpa-conflict-banner,
.wpa-builder-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 13px;
  margin: 6px 0;
  border-radius: 8px;
  font-size: 12.5px;
  line-height: 1.4;
}

.wpa-sync-banner {
  background: var(--jev-t);
  border: 1px solid var(--jev-bd);
  color: var(--jev);
  font-weight: 500;
}

.wpa-conflict-banner {
  background: var(--err-bg);
  border: 1px solid var(--err-bd);
  color: var(--err-strong);
  font-weight: 600;
}

.wpa-builder-banner {
  background: var(--amber-t);
  border: 1px solid var(--amber-bd);
  color: var(--wpa-warn-fg);
  font-weight: 500;
}

.wpa-sync-banner a,
.wpa-conflict-banner a,
.wpa-builder-banner a {
  color: inherit !important;
  font-weight: 600;
  text-decoration: underline;
  white-space: nowrap;
}

/* === Compact Inline Status Textbox === */
.wpa-inline-status textarea,
.wpa-inline-status input {
  background: var(--surface-subtle) !important;
  border: 1px solid var(--rule) !important;
  border-radius: 7px !important;
  color: var(--ink2) !important;
  font-size: 12.5px !important;
  padding: 6px 10px !important;
  min-height: 36px !important;
}

/* === Compact Vietnamese File Upload Dropzones (zero clipping) === */
.gradio-container .gradio-file {
  min-height: 84px !important;
}

.gradio-container .gradio-file .upload-container,
.gradio-container [data-testid="file-upload"],
.gradio-container .gradio-file button.center,
.gradio-container .gradio-file .wrap {
  min-height: 76px !important;
  padding: 8px 12px !important;
  gap: 4px !important;
  font-size: 12.5px !important;
  line-height: 1.3 !important;
}

/* When paired with wpa-vlist, hide duplicate file-table inside gr.File so vlist is single source of truth */
.wpa-upload-paired .file-preview,
.wpa-upload-paired table.file-preview {
  max-height: 44px !important;
  overflow-y: auto !important;
}

.gradio-container .gradio-file .wrap svg,
.gradio-container .gradio-file .icon-wrap svg,
.gradio-container .gradio-file .upload-container svg,
.gradio-container [data-testid="file-upload"] svg {
  width: 18px !important;
  height: 18px !important;
  margin-bottom: 2px !important;
  color: var(--accent);
}

.gradio-container .gradio-file .or,
.gradio-container .gradio-file .upload-container .or {
  display: none !important;
}

/* === Template Code Editor Min Height === */
.wpa-template-code .cm-editor,
.wpa-template-code .cm-scroller,
.wpa-template-code .cm-content {
  min-height: 400px !important;
}

/* === Vertical Image List (square 56x56 thumb left + name/meta right) === */
.wpa-vlist {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 320px;
  overflow-y: auto;
  padding: 2px;
  box-sizing: border-box;
}

.wpa-vlist-item {
  display: flex !important;
  flex-direction: row !important;
  flex-wrap: nowrap !important;
  align-items: center !important;
  justify-content: flex-start !important;
  gap: 10px !important;
  width: 100% !important;
  height: auto !important;
  min-height: 0 !important;
  padding: 6px 9px !important;
  margin: 0 !important;
  background: var(--card) !important;
  border: 1px solid var(--rule) !important;
  border-radius: 8px !important;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03) !important;
  text-align: left !important;
  cursor: pointer;
  box-sizing: border-box !important;
  transition: border-color 0.14s ease, background-color 0.14s ease, box-shadow 0.14s ease !important;
}

.wpa-vlist-item:hover {
  background: #f8fafc !important;
  border-color: #cbd5e1 !important;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.06) !important;
}

.wpa-vlist-item.active {
  background: #eef2ff !important;
  border-color: #4f46e5 !important;
  box-shadow: 0 0 0 1px rgba(79, 70, 229, 0.18), 0 2px 6px rgba(79, 70, 229, 0.08) !important;
}

.wpa-vlist-thumb {
  width: 56px;
  height: 56px;
  min-width: 56px;
  max-width: 56px;
  flex: 0 0 56px;
  border-radius: 6px;
  overflow: hidden;
  border: 1px solid var(--rule);
  background: var(--surface-subtle);
  display: flex;
  align-items: center;
  justify-content: center;
}

.wpa-vlist-item.active .wpa-vlist-thumb {
  border-color: #c7d2fe;
}

.wpa-vlist-thumb img {
  width: 56px !important;
  height: 56px !important;
  max-width: 56px !important;
  max-height: 56px !important;
  object-fit: cover !important;
  display: block !important;
  margin: 0 !important;
}

.wpa-vlist-thumb-empty {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  color: var(--soft);
}

.wpa-vlist-info {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  flex: 1 1 auto;
}

.wpa-vlist-name {
  font-family: var(--sans);
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.wpa-vlist-item.active .wpa-vlist-name {
  color: #312e81;
}

.wpa-vlist-meta {
  font-family: var(--mono);
  font-size: 11px;
  font-weight: 500;
  color: var(--muted);
  line-height: 1.25;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}

.wpa-vlist-badge {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: 5px;
  background: #4f46e5;
  color: #ffffff;
  font-family: var(--mono);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
  line-height: 1.2;
  white-space: nowrap;
}

/* Visually hidden Gradio bridge textbox (excluded from keyboard Tab order) */
.wpa-vlist-bridge {
  position: absolute !important;
  width: 1px !important;
  height: 1px !important;
  min-height: 0 !important;
  padding: 0 !important;
  margin: -1px !important;
  overflow: hidden !important;
  clip: rect(0, 0, 0, 0) !important;
  white-space: nowrap !important;
  border: 0 !important;
  opacity: 0 !important;
  pointer-events: none !important;
}

/* === Interactive 60fps Visual Cropper & Streamlined Studio Presets === */
.wpa-cropper {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--card);
  border: 1px solid var(--rule);
  border-radius: 10px;
  padding: 10px 12px;
  box-shadow: var(--shadow-card);
}

.wpa-cropper-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.wpa-crop-ratios {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  background: var(--paper);
  padding: 3px;
  border-radius: 8px;
  border: 1px solid var(--rule);
}

.wpa-crop-ratio-btn {
  border: 1px solid transparent;
  background: transparent;
  color: var(--ink2);
  font-family: var(--sans);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 6px;
  cursor: pointer;
  line-height: 1.2;
  transition: background-color 0.12s ease, color 0.12s ease, border-color 0.12s ease;
}

.wpa-crop-ratio-btn:hover {
  color: var(--ink);
  background: rgba(255, 255, 255, 0.7);
}

.wpa-crop-ratio-btn.active {
  background: var(--card);
  color: var(--accent);
  border-color: var(--accent-bd);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}

.wpa-crop-bar-right {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.wpa-crop-dims {
  font-family: var(--mono);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--ink2);
  background: var(--surface-subtle);
  border: 1px solid var(--rule);
  border-radius: 6px;
  padding: 4px 8px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.wpa-crop-reset-btn {
  border: 1px solid var(--border-strong);
  background: var(--card);
  color: var(--ink2);
  font-family: var(--sans);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 6px;
  cursor: pointer;
}

.wpa-crop-reset-btn:hover {
  background: var(--surface-subtle);
  color: var(--ink);
}

.wpa-crop-apply-btn {
  border: 1px solid var(--cta);
  background: var(--cta);
  color: #ffffff;
  font-family: var(--sans);
  font-size: 12.5px;
  font-weight: 600;
  padding: 6px 13px;
  border-radius: 7px;
  cursor: pointer;
  box-shadow: 0 1px 2px rgba(79, 70, 229, 0.25);
}

.wpa-crop-apply-btn:hover {
  background: var(--cta-hover);
  border-color: var(--cta-hover);
}

.wpa-cropper-stage {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #111827;
  background-image:
    linear-gradient(45deg, #182132 25%, transparent 25%),
    linear-gradient(-45deg, #182132 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, #182132 75%),
    linear-gradient(-45deg, transparent 75%, #182132 75%);
  background-size: 16px 16px;
  background-position: 0 0, 0 8px, 8px -8px, -8px 0;
  border-radius: 8px;
  padding: 16px;
  min-height: 360px;
  max-height: 440px;
  overflow: hidden;
  user-select: none;
  touch-action: none;
}

.wpa-cropper-frame {
  position: relative;
  display: inline-block;
  line-height: 0;
  max-width: 100%;
  max-height: 400px;
  overflow: hidden;
  border-radius: 3px;
}

.wpa-cropper-img {
  display: block;
  max-width: 100%;
  max-height: 400px;
  width: auto;
  height: auto;
  object-fit: contain;
  pointer-events: none;
  user-select: none;
}

.wpa-crop-box {
  position: absolute;
  box-sizing: border-box;
  border: 2px solid #ffffff;
  box-shadow: 0 0 0 9999px rgba(15, 23, 42, 0.62);
  cursor: move;
  touch-action: none;
}

.wpa-crop-grid {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.wpa-crop-grid span {
  position: absolute;
  background: rgba(255, 255, 255, 0.42);
}

.wpa-crop-grid span:nth-child(1) { left: 33.333%; top: 0; bottom: 0; width: 1px; }
.wpa-crop-grid span:nth-child(2) { left: 66.666%; top: 0; bottom: 0; width: 1px; }
.wpa-crop-grid span:nth-child(3) { top: 33.333%; left: 0; right: 0; height: 1px; }
.wpa-crop-grid span:nth-child(4) { top: 66.666%; left: 0; right: 0; height: 1px; }

.wpa-crop-h {
  position: absolute;
  width: 14px;
  height: 14px;
  background: #ffffff;
  border: 2px solid var(--cta);
  border-radius: 3px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35);
  box-sizing: border-box;
  z-index: 3;
}

.wpa-crop-h::before {
  content: "";
  position: absolute;
  inset: -8px;
}

.wpa-crop-h-nw { top: -7px; left: -7px; cursor: nwse-resize; }
.wpa-crop-h-ne { top: -7px; right: -7px; cursor: nesw-resize; }
.wpa-crop-h-sw { bottom: -7px; left: -7px; cursor: nesw-resize; }
.wpa-crop-h-se { bottom: -7px; right: -7px; cursor: nwse-resize; }
.wpa-crop-h-n { top: -6px; left: 50%; transform: translateX(-50%); width: 22px; height: 10px; cursor: ns-resize; border-radius: 99px; }
.wpa-crop-h-s { bottom: -6px; left: 50%; transform: translateX(-50%); width: 22px; height: 10px; cursor: ns-resize; border-radius: 99px; }
.wpa-crop-h-w { left: -6px; top: 50%; transform: translateY(-50%); width: 10px; height: 22px; cursor: ew-resize; border-radius: 99px; }
.wpa-crop-h-e { right: -6px; top: 50%; transform: translateY(-50%); width: 10px; height: 22px; cursor: ew-resize; border-radius: 99px; }

.wpa-cropper-hint {
  font-size: 12px;
  color: var(--muted);
  line-height: 1.4;
}

.wpa-cropper-empty,
.wpa-studio-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 8px;
  min-height: 360px;
  padding: 28px 24px;
  background: var(--card);
  border: 1px dashed var(--border-strong);
  border-radius: 10px;
}

.wpa-cropper-empty-title,
.wpa-studio-empty-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--ink);
}

.wpa-cropper-empty-sub,
.wpa-studio-empty-sub {
  font-size: 13px;
  color: var(--muted);
  max-width: 44ch;
  line-height: 1.5;
}

.wpa-preset-grid {
  display: grid !important;
  grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
  gap: 6px !important;
  margin-bottom: 6px !important;
}

.wpa-preset-grid > button,
.wpa-preset-grid .gradio-button {
  width: 100% !important;
  min-width: 0 !important;
  height: 34px !important;
  min-height: 34px !important;
  padding: 0 10px !important;
  font-size: 12px !important;
  justify-content: flex-start !important;
}

/* === Crawl & Rewrite Queue / Inline Product Inspector === */
.wpa-crawl-meta {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 6px;
}

.wpa-crawl-meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.wpa-crawl-pages {
  font-size: 12.5px;
  color: #475569;
  font-variant-numeric: tabular-nums;
}

.wpa-crawl-warn {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid #fed7aa;
  background: #fff7ed;
  color: #9a3412;
  font-size: 12.5px;
  line-height: 1.45;
}

.wpa-crawl-inspector {
  margin-top: 8px;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.wpa-crawl-inspector-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.wpa-crawl-inspector-head strong {
  font-size: 14px;
  color: #0f172a;
  line-height: 1.35;
}

.wpa-crawl-url {
  margin-top: 2px;
  font-size: 12px;
  word-break: break-all;
}

.wpa-crawl-url a {
  color: #4338ca;
  text-decoration: none;
  padding: 0;
  margin: 0;
  display: inline;
}

.wpa-crawl-url a:hover {
  text-decoration: underline;
}

.wpa-crawl-facts {
  font-size: 12.5px;
  color: #334155;
  font-variant-numeric: tabular-nums;
  line-height: 1.5;
}

.wpa-crawl-thumbs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.wpa-crawl-thumbs img {
  width: 60px;
  height: 60px;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
}

.wpa-crawl-more {
  font-size: 12px;
  font-weight: 600;
  color: #475569;
  padding: 4px 8px;
  border-radius: 6px;
  background: #f1f5f9;
}

.wpa-crawl-snippet {
  font-size: 12.5px;
  line-height: 1.55;
  color: #334155;
  white-space: pre-line;
  padding: 8px 0 0;
  border-top: 1px solid #e2e8f0;
  background: transparent;
  max-height: 130px;
  overflow-y: auto;
}

.wpa-crawl-snippet-muted {
  color: #64748b;
  font-style: italic;
}

/* Kết quả chạy lô nằm đầu cột trái; chừa chỗ cho thanh tiến độ để chữ không chồng lên nhau */
.wpa-crawl-results {
  background: var(--card) !important;
  border: 1px solid var(--rule) !important;
  border-radius: 10px !important;
  box-shadow: var(--shadow-card) !important;
  padding: 8px 14px 12px !important;
  gap: 8px !important;
  scroll-margin-top: 120px;
}

.wpa-run-status:has(.progress-text, .progress-level, .eta-bar) {
  min-height: 72px !important;
}

/* === Dataframe: tiêu đề một cỡ, bỏ biểu tượng khóa của cột chỉ đọc === */
.gradio-container .table-wrap th .header-content span {
  white-space: normal !important;
  line-height: 1.3 !important;
}

.gradio-container th .header-icons [aria-label="Static column"] {
  display: none !important;
}

/* Thẻ "Lịch đang chọn" ở tab Hẹn đăng */
.wpa-job-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 8px;
  padding: 12px 14px;
  border: 1px solid var(--rule);
  border-radius: 10px;
  background: var(--card);
  font-size: 13px;
  color: #475569;
}

.wpa-job-card strong {
  font-size: 14px;
  color: #0f172a;
}

.wpa-job-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.wpa-job-card-empty {
  border-style: dashed;
  background: transparent;
}

/* Lịch của nhiều website: mỗi website một dòng, không dính liền nhau */
.wpa-jobs-table [role="gridcell"] span {
  white-space: pre-line !important;
}

/* Ô tích đứng thẳng hàng với ô nhập có nhãn ở cùng dòng */
.wpa-inline-opts,
.wpa-inline-opts > .form {
  align-items: flex-end !important;
}

.wpa-inline-opts .block:has(> label > input[type="checkbox"]),
.wpa-inline-opts .block:has(input[type="checkbox"]) {
  min-height: 38px !important;
  display: flex !important;
  align-items: center !important;
}

/* "Riêng mỗi site" nằm gọn một dòng trong thanh nhập */
.wpa-filter-bar .block:has(> label > input[type="checkbox"]) label,
.wpa-filter-bar .checkbox-container {
  white-space: nowrap !important;
}

.wpa-filter-bar .block:has(> .checkbox-container) {
  flex: 0 0 auto !important;
  width: max-content !important;
  min-width: max-content !important;
  overflow: visible !important;
}

/* === Accordion: cả dải tiêu đề đều bấm được === */
.gradio-container .gr-accordion > button.label-wrap {
  width: calc(100% + 22px) !important;
  margin: -9px -11px !important;
  padding: 9px 11px !important;
  min-height: 38px !important;
  border-radius: 9px !important;
  font-weight: 600 !important;
  text-align: left !important;
  transition: background-color 0.15s ease !important;
}

.gradio-container .gr-accordion > button.label-wrap:hover {
  background: var(--surface-subtle) !important;
}

.gradio-container .gr-accordion > button.label-wrap.open {
  margin-bottom: -1px !important;
}

/* Gradio 6 gắn class của gr.Group lên 2 thẻ lồng nhau: chỉ giữ khung ngoài */
.wpa-tax-card > .wpa-tax-card {
  border: none !important;
  box-shadow: none !important;
  padding: 0 !important;
  border-radius: 0 !important;
}

.wpa-tax-card > .styler {
  overflow: visible !important;
  gap: 8px !important;
}

/* === Clean Form Spacing & Containers === */
.html-container {
  padding: 0 !important;
}

.prose p {
  margin: 4px 0;
}

.wpa-shutdown-row {
  justify-content: flex-end !important;
  align-items: center !important;
  gap: 8px !important;
  margin: 0 !important;
  padding: 0 !important;
}

/* === Reduced Motion Preference === */
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}

/* === Responsive Mobile & Tablet Breakpoint (<= 768px) === */
@media (max-width: 768px) {
  /* Recover horizontal viewport lost to Gradio double padding */
  .gradio-container,
  gradio-app .gradio-container {
    padding: 6px 8px 24px !important;
  }

  gradio-app .main,
  gradio-app .main.fillable,
  .gradio-container > .main,
  .gradio-container > .main.fillable,
  div.main.fillable {
    padding-left: 4px !important;
    padding-right: 4px !important;
  }

  /* Compact single-row header keeping both brand and shutdown button visible */
  .wpa-header-row {
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    justify-content: space-between !important;
    padding: 6px 10px !important;
    gap: 6px !important;
    min-height: 44px;
  }

  .wpa-header-row > div {
    flex: 0 1 auto !important;
    width: auto !important;
    min-width: 0 !important;
  }

  .wpa-brand {
    gap: 6px;
    min-width: 0;
  }

  .wpa-brand-mark {
    width: 24px;
    height: 24px;
    border-radius: 6px;
  }

  .wpa-brand-title {
    font-size: 15.5px;
    white-space: nowrap;
  }

  .wpa-sec-title {
    font-size: 15px;
  }

  .wpa-version-pill {
    display: none;
  }

  /* Keep all 5 top-level tabs directly accessible via horizontal scroll (never buried behind ...) */
  .wpa-main-tabs > .tab-wrapper > .tab-container[role="tablist"] {
    overflow-x: auto !important;
    overflow-y: hidden !important;
    flex-wrap: nowrap !important;
    scrollbar-width: none;
    -webkit-overflow-scrolling: touch;
  }

  .wpa-main-tabs > .tab-wrapper > .tab-container[role="tablist"]::-webkit-scrollbar {
    display: none;
  }

  .wpa-main-tabs > .tab-wrapper > .tab-container[role="tablist"] > button[role="tab"] {
    padding: 10px 12px !important;
    min-height: 44px !important;
    flex-shrink: 0 !important;
    font-size: 13px !important;
  }

  /* Prevent fixed min_width columns from squeezing or overflowing 390px screens */
  .gradio-container .column,
  .gradio-container .gradio-column {
    min-width: 0 !important;
  }

  /* 2-column compact KPI grid on phones */
  .wpa-kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
    gap: 8px !important;
  }

  .wpa-kpi-card {
    padding: 10px 11px !important;
  }

  .wpa-kpi-value {
    font-size: 22px !important;
  }

  .wpa-editorial-steps {
    grid-template-columns: 1fr !important;
  }

  /* Touch-friendly 44px targets on mobile */
  button.lg,
  button.sm,
  a.lg,
  a.sm,
  .gradio-button {
    min-height: 44px !important;
    height: auto !important;
    padding: 8px 12px !important;
  }

  .wpa-header-row .wpa-shutdown-row button.stop,
  .wpa-header-row .wpa-shutdown-row button.secondary {
    min-height: 32px !important;
    height: 32px !important;
    padding: 0 8px !important;
    font-size: 11.5px !important;
    gap: 5px !important;
  }

  .wpa-sticky-bar {
    bottom: 6px !important;
    padding: 8px 10px !important;
    gap: 6px !important;
    flex-wrap: wrap !important;
  }

  .wpa-publish-pill {
    white-space: normal !important;
    line-height: 1.35 !important;
    max-width: 100% !important;
  }
}
"""
