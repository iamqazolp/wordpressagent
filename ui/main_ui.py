from __future__ import annotations

import logging
from pathlib import Path
import gradio as gr

from ui.theme import build_header_html
from ui.tab_create import (
    build_tab_create, run_pipeline_ui, publish_to_sites_ui, schedule_post_ui, save_draft_articles_ui,
    on_change_preview_site, on_edit_title, on_edit_short_desc, on_toggle_edit_mode, on_save_html_edit,
    refresh_site_pickers,
)
from ui.tab_crawler import build_tab_crawler, handle_run_crawl_batch
from services import crawler as crawler_service
from ui.seo_panel import refresh_seo_panel
from ui.app_control import build_app_control
from ui.common import begin_exclusive, end_exclusive
from ui.taxonomy_panel import (
    refresh_taxonomy_controls, on_categories_input, on_tags_input,
    on_sync_categories, on_ai_suggest, autofill_taxonomy,
)
from ui.tab_scheduler import build_tab_scheduler, fetch_scheduler_data
from ui.taxonomy_records import history_load as history_load_taxonomy
from ui.tab_templates import (
    NEW_TEMPLATE_CHOICE, build_tab_templates, handle_save_template, handle_delete_template
)
from ui.sync_panel import check_duplicates_for_articles
from ui.tab_remote import build_tab_remote, refresh_sites as refresh_remote_sites
from ui.tab_sites import (
    build_tab_sites, handle_save_site, handle_delete_site, handle_test_connection_ui, on_select_site_for_edit, handle_clear_watermark
)
from ui.tab_history import (
    build_tab_history, fetch_history_view, on_select_history_post
)

logger = logging.getLogger(__name__)


def _read_version() -> str:
    try:
        return (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _mirror_site_update(create_cb):
    """Tiện ích sao chép choices/value an toàn từ gr.update() (giữ tương thích ngược)."""
    if not isinstance(create_cb, dict):
        return gr.update()
    return gr.update(**{k: create_cb[k] for k in ("choices", "value") if k in create_cb})


def create_app() -> gr.Blocks:
    """Build and return the streamlined Gradio Blocks app (6 flat focused tabs)."""
    with gr.Blocks(title="WordPress Agent", fill_width=True) as demo:
        # State lưu trữ danh sách bài viết theo từng site: {site_name: {title, raw_html, preview_html}}
        articles_state = gr.State({})
        current_preview_site_state = gr.State("")

        with gr.Row(equal_height=True, elem_classes=["wpa-header-row"]):
            with gr.Column(scale=1, min_width=240):
                gr.HTML(build_header_html(_read_version()))
            with gr.Column(scale=0, min_width=240):
                build_app_control()

        with gr.Tabs(elem_classes=["wpa-main-tabs"]) as main_tabs:
            with gr.TabItem("Tạo bài", id="tab-create"):
                create_comps = build_tab_create()

            with gr.TabItem("Crawl & Xào bài", id="tab-crawl") as tab_crawl_item:
                crawler_comps = build_tab_crawler()

            with gr.TabItem("Kho bài", id="tab-posts") as tab_history_item:
                history_comps = build_tab_history()

            with gr.TabItem("Quản lý bài WP", id="tab-remote") as tab_remote_item:
                remote_comps = build_tab_remote()

            with gr.TabItem("Hẹn đăng", id="tab-schedule") as tab_scheduler_item:
                scheduler_comps = build_tab_scheduler()

            with gr.TabItem("Cài đặt", id="tab-settings"):
                with gr.Tabs():
                    with gr.TabItem("Website"):
                        sites_comps = build_tab_sites()
                    with gr.TabItem("Mẫu prompt"):
                        templates_comps = build_tab_templates()

        # =====================================================================
        # EVENT WIRING (Tab 1: Tạo bài)
        # =====================================================================
        seo_inputs = [
            articles_state,
            current_preview_site_state,
            create_comps['image_input'],
            create_comps['post_type_selector'],
        ]

        def _refresh_seo_after(event):
            return event.then(fn=refresh_seo_panel, inputs=seo_inputs, outputs=[create_comps['seo_panel']])

        tax_inputs = [articles_state, current_preview_site_state, create_comps['post_type_selector']]
        tax_outputs = [create_comps['category_dropdown'], create_comps['tags_input'], create_comps['taxonomy_status']]

        def _refresh_taxonomy_after(event):
            return event.then(fn=refresh_taxonomy_controls, inputs=tax_inputs, outputs=tax_outputs)

        _refresh_taxonomy_after(_refresh_seo_after(create_comps['create_btn'].click(
            fn=run_pipeline_ui,
            inputs=[
                create_comps['product_input'],
                create_comps['image_input'],
                create_comps['extra_urls_input'],
                create_comps['user_notes_input'],
                create_comps['sites_selector'],
                create_comps['randomize_checkbox'],
                create_comps['template_selector'],
                create_comps['short_desc_note'],
            ],
            outputs=[
                create_comps['preview_site_selector'],
                create_comps['title_output'],
                create_comps['short_desc_editor'],
                create_comps['preview_output'],
                articles_state,
                current_preview_site_state,
                create_comps['status_box'],
            ],
            show_progress=True,
        )).then(
            fn=autofill_taxonomy,
            inputs=[articles_state, create_comps['post_type_selector']],
            outputs=[articles_state],
            show_progress='minimal',
        ))

        _refresh_taxonomy_after(_refresh_seo_after(create_comps['preview_site_selector'].change(
            fn=on_change_preview_site,
            inputs=[
                create_comps['preview_site_selector'],
                articles_state,
                create_comps['edit_mode_state']
            ],
            outputs=[
                create_comps['title_output'],
                create_comps['short_desc_editor'],
                create_comps['preview_output'],
                create_comps['html_editor'],
                current_preview_site_state,
            ],
        )))

        _refresh_seo_after(create_comps['title_output'].change(
            fn=on_edit_title,
            inputs=[create_comps['title_output'], current_preview_site_state, articles_state],
            outputs=[articles_state],
        ))

        _refresh_seo_after(create_comps['short_desc_editor'].change(
            fn=on_edit_short_desc,
            inputs=[create_comps['short_desc_editor'], current_preview_site_state, articles_state],
            outputs=[articles_state],
        ))

        create_comps['image_input'].change(fn=refresh_seo_panel, inputs=seo_inputs, outputs=[create_comps['seo_panel']])
        _refresh_taxonomy_after(
            create_comps['post_type_selector'].change(fn=refresh_seo_panel, inputs=seo_inputs, outputs=[create_comps['seo_panel']])
        )

        create_comps['category_dropdown'].input(
            fn=on_categories_input,
            inputs=[create_comps['category_dropdown'], current_preview_site_state, articles_state, create_comps['post_type_selector']],
            outputs=[articles_state],
        )
        create_comps['tags_input'].input(
            fn=on_tags_input,
            inputs=[create_comps['tags_input'], current_preview_site_state, articles_state],
            outputs=[articles_state],
        )
        create_comps['btn_sync_categories'].click(
            fn=on_sync_categories,
            inputs=tax_inputs,
            outputs=tax_outputs,
        )
        create_comps['btn_ai_taxonomy'].click(
            fn=on_ai_suggest,
            inputs=tax_inputs,
            outputs=[articles_state] + tax_outputs,
        )

        create_comps['toggle_edit_btn'].click(
            fn=on_toggle_edit_mode,
            inputs=[create_comps['edit_mode_state'], current_preview_site_state, articles_state],
            outputs=[
                create_comps['preview_output'],
                create_comps['html_editor'],
                create_comps['save_html_btn'],
                create_comps['edit_mode_state'],
            ],
        )

        _refresh_seo_after(create_comps['save_html_btn'].click(
            fn=on_save_html_edit,
            inputs=[
                create_comps['html_editor'],
                current_preview_site_state,
                articles_state,
                create_comps['image_input']
            ],
            outputs=[articles_state],
        ).then(
            fn=on_change_preview_site,
            inputs=[
                current_preview_site_state,
                articles_state,
                create_comps['edit_mode_state']
            ],
            outputs=[
                create_comps['title_output'],
                create_comps['short_desc_editor'],
                create_comps['preview_output'],
                create_comps['html_editor'],
                current_preview_site_state,
            ],
        ))

        history_detail_outputs = [
            history_comps['title_input'],
            history_comps['short_desc_input'],
            history_comps['reg_price_input'],
            history_comps['sale_price_input'],
            history_comps['post_type_selector'],
            history_comps['post_status_selector'],
            history_comps['preview_output'],
            history_comps['html_editor'],
            history_comps['post_info_box'],
            history_comps['images_gallery'],
            history_comps['images_upload'],
        ]

        def _on_publish_and_sync(art_state, imgs, p_status, p_type, r_price, s_price, opt_img, rem_bg, s_filter, st_filter, wm_chk=True,
                                 progress=gr.Progress()):
            msg = publish_to_sites_ui(art_state, imgs, p_status, p_type, r_price, s_price, optimize_images=opt_img,
                                      remove_bg=rem_bg, apply_watermark=wm_chk, progress=progress)
            df, choices = fetch_history_view(s_filter, st_filter)
            new_val = choices[0] if choices else None
            return msg, df, gr.update(choices=choices, value=new_val)

        create_comps['check_dup_btn'].click(
            fn=check_duplicates_for_articles,
            inputs=[articles_state, create_comps['post_type_selector']],
            outputs=[create_comps['dup_result']],
        )

        create_comps['publish_btn'].click(
            fn=begin_exclusive("publish", "Đang đăng...", "**Đang đăng bài...** Tải ảnh và gửi lên từng website."),
            outputs=[create_comps['publish_result'], create_comps['publish_btn']],
            queue=False,
            show_progress="hidden",
        ).success(
            fn=_on_publish_and_sync,
            inputs=[
                articles_state,
                create_comps['image_input'],
                create_comps['post_status_selector'],
                create_comps['post_type_selector'],
                create_comps['regular_price_input'],
                create_comps['sale_price_input'],
                create_comps['img_optimize_chk'],
                create_comps['img_remove_bg_chk'],
                history_comps['site_filter'],
                history_comps['status_filter'],
                create_comps['img_watermark_chk'],
            ],
            outputs=[
                create_comps['publish_result'],
                history_comps['history_table'],
                history_comps['post_selector'],
            ],
            show_progress=True,
        ).then(
            fn=end_exclusive("publish", "Đăng lên website"),
            outputs=[create_comps['publish_btn']],
            queue=False,
        ).then(
            fn=on_select_history_post,
            inputs=[history_comps['post_selector']],
            outputs=history_detail_outputs,
        )

        def _on_save_draft_and_sync(art_state, imgs, p_type, r_price, s_price, s_filter, st_filter):
            msg = save_draft_articles_ui(art_state, imgs, p_type, r_price, s_price)
            df, choices = fetch_history_view(s_filter, st_filter)
            new_val = choices[0] if choices else None
            return msg, df, gr.update(choices=choices, value=new_val)

        create_comps['save_draft_btn'].click(
            fn=_on_save_draft_and_sync,
            inputs=[
                articles_state,
                create_comps['image_input'],
                create_comps['post_type_selector'],
                create_comps['regular_price_input'],
                create_comps['sale_price_input'],
                history_comps['site_filter'],
                history_comps['status_filter'],
            ],
            outputs=[
                create_comps['publish_result'],
                history_comps['history_table'],
                history_comps['post_selector'],
            ],
        ).then(
            fn=on_select_history_post,
            inputs=[history_comps['post_selector']],
            outputs=history_detail_outputs,
        )

        site_names_state = create_comps['site_names_state']
        create_comps['schedule_btn'].click(
            fn=lambda mode, *rest: schedule_post_ui(
                *rest[:7], mode == "Mỗi website một giờ", *rest[7:],
            ),
            inputs=[
                create_comps['schedule_mode'],
                articles_state,
                create_comps['image_input'],
                create_comps['post_status_selector'],
                create_comps['post_type_selector'],
                create_comps['regular_price_input'],
                create_comps['sale_price_input'],
                create_comps['schedule_datetime_picker'],
                site_names_state,
                *create_comps['site_time_pickers'],
            ],
            outputs=[create_comps['schedule_result']],
        ).then(
            fn=fetch_scheduler_data,
            inputs=[],
            outputs=[scheduler_comps['jobs_table']],
        )

        # =====================================================================
        # EVENT WIRING (Tab 2/3/4: Tự làm mới dữ liệu khi chuyển tab)
        # =====================================================================
        def _on_switch_to_history_tab(site_f, status_f, current_choice):
            df, choices = fetch_history_view(site_f, status_f)
            val = current_choice if (current_choice and current_choice in choices) else (choices[0] if choices else None)
            return df, gr.update(choices=choices, value=val)

        tab_history_item.select(
            fn=_on_switch_to_history_tab,
            inputs=[history_comps['site_filter'], history_comps['status_filter'], history_comps['post_selector']],
            outputs=[history_comps['history_table'], history_comps['post_selector']],
        ).then(
            fn=on_select_history_post,
            inputs=[history_comps['post_selector']],
            outputs=history_detail_outputs,
        ).then(
            fn=history_load_taxonomy,
            inputs=[history_comps['post_selector'], history_comps['post_type_selector']],
            outputs=[history_comps['taxonomy']['categories'], history_comps['taxonomy']['tags'], history_comps['taxonomy']['status']],
        )

        tab_remote_item.select(fn=refresh_remote_sites, inputs=[remote_comps['site']], outputs=[remote_comps['site']])
        tab_scheduler_item.select(fn=fetch_scheduler_data, inputs=[], outputs=[scheduler_comps['jobs_table']])

        # =====================================================================
        # EVENT WIRING (Tab 2: Crawl & Xào bài -> đồng bộ Kho bài & Hẹn đăng)
        # =====================================================================
        def _on_crawl_batch_and_sync(
            items, queue_df, target_sites, template_choice, randomize_enabled,
            price_mode, price_percent, round_step, download_images, max_images,
            optimize_images, apply_watermark, auto_taxonomy, user_notes,
            output_mode, post_status, schedule_start, post_gap_minutes, site_gap_minutes,
            s_filter, st_filter,
            progress=gr.Progress(),
        ):
            panel_upd, res_df, summary_md = handle_run_crawl_batch(
                items, queue_df, target_sites, template_choice, randomize_enabled,
                price_mode, price_percent, round_step, download_images, max_images,
                optimize_images, apply_watermark, auto_taxonomy, user_notes,
                output_mode, post_status, schedule_start, post_gap_minutes, site_gap_minutes,
                progress=progress,
            )
            hist_df, hist_choices = fetch_history_view(s_filter, st_filter)
            new_val = hist_choices[0] if hist_choices else None
            sched_df = fetch_scheduler_data()
            res_upd = gr.update(value=res_df, visible=not res_df.empty)
            return panel_upd, res_upd, summary_md, hist_df, gr.update(choices=hist_choices, value=new_val), sched_df

        crawler_comps['run_btn'].click(
            fn=begin_exclusive("crawl", "Đang xào bài...", gr.update(visible=True), "", gr.update(visible=False)),
            outputs=[
                crawler_comps['results_panel'],
                crawler_comps['run_status_md'],
                crawler_comps['results_table'],
                crawler_comps['run_btn'],
            ],
            queue=False,
            show_progress="hidden",
            scroll_to_output=True,
        ).success(
            fn=_on_crawl_batch_and_sync,
            inputs=[
                crawler_comps['items_state'],
                crawler_comps['queue_table'],
                crawler_comps['target_sites'],
                crawler_comps['template_selector'],
                crawler_comps['randomize_chk'],
                crawler_comps['price_mode'],
                crawler_comps['price_percent'],
                crawler_comps['price_round_step'],
                crawler_comps['download_images_chk'],
                crawler_comps['max_images_num'],
                crawler_comps['img_optimize_chk'],
                crawler_comps['img_watermark_chk'],
                crawler_comps['auto_taxonomy_chk'],
                crawler_comps['user_notes_input'],
                crawler_comps['output_mode'],
                crawler_comps['post_status'],
                crawler_comps['schedule_start'],
                crawler_comps['post_gap_num'],
                crawler_comps['site_gap_num'],
                history_comps['site_filter'],
                history_comps['status_filter'],
            ],
            outputs=[
                crawler_comps['results_panel'],
                crawler_comps['results_table'],
                crawler_comps['run_status_md'],
                history_comps['history_table'],
                history_comps['post_selector'],
                scheduler_comps['jobs_table'],
            ],
            show_progress=True,
            show_progress_on=[crawler_comps['run_status_md']],
        ).then(
            fn=end_exclusive("crawl", "Bắt đầu xào bài"),
            outputs=[crawler_comps['run_btn']],
            queue=False,
        )

        # =====================================================================
        # EVENT WIRING (Tab 6: Cài đặt — Mẫu prompt & Website)
        # =====================================================================
        def _crawl_template_update():
            return gr.update(choices=crawler_service.list_template_choices())

        def _on_save_template_sync(name, category, content, is_default, current_sel):
            msg, updated_dd, val, create_choices = handle_save_template(name, category, content, is_default, current_sel)
            return msg, updated_dd, val, create_choices, _crawl_template_update()

        def _on_delete_template_sync(current_sel):
            msg, updated_dd, val, create_choices = handle_delete_template(current_sel)
            clean_name = "" if val == NEW_TEMPLATE_CHOICE else val
            return (
                msg,
                updated_dd,
                clean_name,
                create_choices,
                _crawl_template_update(),
                gr.update(visible=True),
                gr.update(visible=False),
            )

        templates_comps['btn_save'].click(
            fn=_on_save_template_sync,
            inputs=[
                templates_comps['input_name'],
                templates_comps['input_category'],
                templates_comps['input_content'],
                templates_comps['input_is_default'],
                templates_comps['template_selector'],
            ],
            outputs=[
                templates_comps['status_output'],
                templates_comps['template_selector'],
                templates_comps['input_name'],
                create_comps['template_selector'],
                crawler_comps['template_selector'],
            ],
        )

        templates_comps['btn_confirm_delete'].click(
            fn=_on_delete_template_sync,
            inputs=[templates_comps['template_selector']],
            outputs=[
                templates_comps['status_output'],
                templates_comps['template_selector'],
                templates_comps['input_name'],
                create_comps['template_selector'],
                crawler_comps['template_selector'],
                templates_comps['btn_delete'],
                templates_comps['confirm_delete_row'],
            ],
        )

        def _on_select_site_ui(selected_choice):
            out = on_select_site_for_edit(selected_choice)
            wm_preview = out[8]
            return (
                *out[:8],
                gr.update(value=wm_preview, visible=bool(wm_preview)),
                out[9],
                out[10],
                gr.update(visible=True),
                gr.update(visible=False),
            )

        sites_comps['site_select_edit'].change(
            fn=_on_select_site_ui,
            inputs=[sites_comps['site_select_edit']],
            outputs=[
                sites_comps['input_site_name'],
                sites_comps['input_site_url'],
                sites_comps['input_client_key'],
                sites_comps['input_client_secret'],
                sites_comps['input_wp_user'],
                sites_comps['input_wp_pass'],
                sites_comps['input_watermark_pos'],
                sites_comps['input_watermark_opacity'],
                sites_comps['current_watermark_preview'],
                sites_comps['input_watermark_file'],
                sites_comps['manage_status'],
                sites_comps['btn_delete_site'],
                sites_comps['confirm_delete_site_row'],
            ],
        )

        _pickers = create_comps['site_time_pickers']
        _refresh_pickers = dict(
            fn=lambda: refresh_site_pickers(len(_pickers)),
            outputs=[create_comps['site_names_state'], *_pickers],
        )

        def _sync_sites_on_save(name, url, key, secret, user, pwd, wm_file, wm_pos, wm_opacity, current_sel):
            status_msg, table_md, edit_dd, create_cb, wm_preview, wm_input = handle_save_site(
                name, url, key, secret, user, pwd, wm_file, wm_pos, wm_opacity, current_sel
            )
            wm_upd = gr.update(value=wm_preview, visible=bool(wm_preview)) if not isinstance(wm_preview, dict) else wm_preview
            all_names = crawler_service.list_site_names()
            conn_dd = gr.update(choices=all_names, value=all_names[0] if all_names else None)
            return status_msg, table_md, edit_dd, create_cb, _mirror_site_update(create_cb), conn_dd, wm_upd, wm_input

        def _sync_sites_on_delete(current_sel):
            status_msg, table_md, edit_dd, create_cb, wm_preview = handle_delete_site(current_sel)
            all_names = crawler_service.list_site_names()
            conn_dd = gr.update(choices=all_names, value=all_names[0] if all_names else None)
            return (
                status_msg,
                table_md,
                edit_dd,
                create_cb,
                _mirror_site_update(create_cb),
                conn_dd,
                gr.update(value=wm_preview, visible=bool(wm_preview)),
                gr.update(visible=True),
                gr.update(visible=False),
            )

        def _on_clear_watermark_ui(current_sel):
            status_msg, wm_preview, table_md = handle_clear_watermark(current_sel)
            return status_msg, gr.update(value=wm_preview, visible=bool(wm_preview)), table_md

        sites_comps['btn_save_site'].click(
            fn=_sync_sites_on_save,
            inputs=[
                sites_comps['input_site_name'],
                sites_comps['input_site_url'],
                sites_comps['input_client_key'],
                sites_comps['input_client_secret'],
                sites_comps['input_wp_user'],
                sites_comps['input_wp_pass'],
                sites_comps['input_watermark_file'],
                sites_comps['input_watermark_pos'],
                sites_comps['input_watermark_opacity'],
                sites_comps['site_select_edit'],
            ],
            outputs=[
                sites_comps['manage_status'],
                sites_comps['sites_table_view'],
                sites_comps['site_select_edit'],
                create_comps['sites_selector'],
                crawler_comps['target_sites'],
                crawler_comps['connected_site'],
                sites_comps['current_watermark_preview'],
                sites_comps['input_watermark_file'],
            ],
        ).then(**_refresh_pickers)

        sites_comps['btn_confirm_delete_site'].click(
            fn=_sync_sites_on_delete,
            inputs=[sites_comps['site_select_edit']],
            outputs=[
                sites_comps['manage_status'],
                sites_comps['sites_table_view'],
                sites_comps['site_select_edit'],
                create_comps['sites_selector'],
                crawler_comps['target_sites'],
                crawler_comps['connected_site'],
                sites_comps['current_watermark_preview'],
                sites_comps['btn_delete_site'],
                sites_comps['confirm_delete_site_row'],
            ],
        ).then(**_refresh_pickers)

        sites_comps['btn_clear_watermark'].click(
            fn=_on_clear_watermark_ui,
            inputs=[sites_comps['site_select_edit']],
            outputs=[
                sites_comps['manage_status'],
                sites_comps['current_watermark_preview'],
                sites_comps['sites_table_view'],
            ],
        )

        sites_comps['btn_test_site'].click(
            fn=handle_test_connection_ui,
            inputs=[
                sites_comps['input_site_url'],
                sites_comps['input_client_key'],
                sites_comps['input_client_secret'],
                sites_comps['input_wp_user'],
                sites_comps['input_wp_pass']
            ],
            outputs=[sites_comps['manage_status']],
        )

    return demo
