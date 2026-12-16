import json
import threading
import flet as ft

from scraper import fetch_all_ads

SUBCATEGORY_BADGE_COLORS = {
    "4/B": ("#1E3A8A", ft.colors.BLUE_200),
    "Mahalli": ("#581C87", ft.colors.PURPLE_200),
    "Diğer": ("#334155", ft.colors.GREY_300),
    "Üniversite": ("#1E3A8A", ft.colors.CYAN_200),
    "Araştırma Görevlisi": ("#164E63", ft.colors.CYAN_200),
    "Öğretim Görevlisi": ("#312E81", ft.colors.INDIGO_200),
}

GROUP_TITLES = [
    ("4/B", "4/B Sözleşmeli İlanlar", ft.icons.ASSIGNMENT_IND, ft.colors.BLUE_300),
    ("Mahalli", "Mahalli İlanlar (Belediye / İl Özel)", ft.icons.LOCATION_CITY, ft.colors.PURPLE_300),
    ("Diğer", "Diğer Memurluk İlanları", ft.icons.WORK, ft.colors.GREY_300),
]


def main(page: ft.Page):
    page.title = "Kariyer Radarı"
    page.theme_mode = ft.ThemeMode.DARK
    page.window_width = 430
    page.window_height = 840
    page.padding = 0
    page.bgcolor = "#0F172A"

    suitable_filter_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=8)
    unsuitable_filter_row = ft.Row(scroll=ft.ScrollMode.AUTO, spacing=8)

    suitable_list = ft.ListView(
        expand=True,
        spacing=10,
        padding=ft.padding.only(left=15, right=15, top=8, bottom=15),
    )
    unsuitable_list = ft.ListView(
        expand=True,
        spacing=10,
        padding=ft.padding.only(left=15, right=15, top=8, bottom=15),
    )
    university_list = ft.ListView(expand=True, spacing=10, padding=15)

    last_results = {
        "civil_suitable": [],
        "civil_unsuitable": [],
        "university_suitable": [],
    }
    active_filters = {
        "suitable": "Tümü",
        "unsuitable": "Tümü",
    }

    try:
        ad_statuses = json.loads(page.client_storage.get("kariyer_radar_ad_statuses") or "{}")
    except Exception:
        ad_statuses = {}

    def save_ad_status(link: str, viewed: bool, decision: str):
        ad_statuses[link] = {"viewed": viewed, "decision": decision}
        page.client_storage.set("kariyer_radar_ad_statuses", json.dumps(ad_statuses, ensure_ascii=False))

    def decision_color(value: str) -> str:
        if value == "Başvuruya uygun":
            return "#14532D"
        if value == "Uygun değil":
            return "#7F1D1D"
        return "#334155"

    def build_category_chip(label: str) -> ft.Container:
        bg, fg = SUBCATEGORY_BADGE_COLORS.get(label, ("#334155", ft.colors.GREY_200))
        return ft.Container(
            content=ft.Text(label, size=11, color=fg, weight=ft.FontWeight.BOLD),
            bgcolor=bg,
            padding=ft.padding.symmetric(horizontal=9, vertical=5),
            border_radius=12,
        )

    def create_ad_card(ad: dict, section: str) -> ft.Card:
        title = ad["title"]
        source = ad["source"]
        link = ad["link"]
        rg_pdf_url = ad.get("rg_pdf_url", "")
        deadline = ad.get("deadline", "")
        match_reason = ad.get("match_reason", "")
        match_snippet = ad.get("match_snippet", "")
        needs_manual_check = bool(ad.get("needs_manual_check", False))
        subcategories = ad.get("subcategories") or [ad.get("category", "Diğer")]

        if section == "suitable":
            accent_color = ft.colors.GREEN_400
            card_icon = ft.icons.VERIFIED
        elif section == "university":
            accent_color = ft.colors.BLUE_400
            card_icon = ft.icons.SCHOOL
        else:
            accent_color = ft.colors.AMBER_300 if needs_manual_check else ft.colors.GREY_400
            card_icon = ft.icons.LOCATION_CITY if "Mahalli" in subcategories else ft.icons.WORK

        saved = ad_statuses.get(link, {})
        viewed_value = bool(saved.get("viewed", False))
        decision_value = saved.get("decision", "Karar bekliyor")

        status_badge = ft.Container(
            content=ft.Text(decision_value, size=11, color=ft.colors.WHITE, weight=ft.FontWeight.BOLD),
            bgcolor=decision_color(decision_value),
            padding=ft.padding.symmetric(horizontal=10, vertical=5),
            border_radius=12,
        )

        viewed_checkbox = ft.Checkbox(
            label="İnceledim",
            value=viewed_value,
            active_color=ft.colors.INDIGO_400,
            on_change=lambda e: save_ad_status(link, e.control.value, decision_dropdown.value),
        )

        def on_decision_change(e):
            selected = e.control.value
            save_ad_status(link, viewed_checkbox.value, selected)
            status_badge.content = ft.Text(selected, size=11, color=ft.colors.WHITE, weight=ft.FontWeight.BOLD)
            status_badge.bgcolor = decision_color(selected)
            page.update()

        decision_dropdown = ft.Dropdown(
            label="Başvuru durumu",
            expand=True,
            text_size=13,
            content_padding=ft.padding.symmetric(horizontal=10, vertical=8),
            value=decision_value,
            options=[
                ft.dropdown.Option("Karar bekliyor"),
                ft.dropdown.Option("Başvuruya uygun"),
                ft.dropdown.Option("Uygun değil"),
            ],
            on_change=on_decision_change,
        )

        subtitle_text = f"Kaynak: {source}"
        if deadline:
            subtitle_text += f"  •  Son: {deadline}"

        info_controls = []
        if section in ("suitable", "university"):
            info_controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Icon(ft.icons.CHECK_CIRCLE, size=15, color=ft.colors.GREEN_300),
                            ft.Text(
                                match_reason,
                                size=12,
                                color=ft.colors.GREEN_200,
                                weight=ft.FontWeight.BOLD,
                                expand=True,
                            ),
                        ],
                        spacing=6,
                    ),
                    bgcolor="#14532D",
                    padding=ft.padding.symmetric(horizontal=10, vertical=6),
                    border_radius=8,
                )
            )
            if match_snippet:
                info_controls.append(
                    ft.Text(
                        match_snippet,
                        size=11,
                        color=ft.colors.GREY_300,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                    )
                )
        else:
            if needs_manual_check:
                chip_bg = "#78350F"
                chip_fg = ft.colors.AMBER_200
                chip_text = "Tablo görselde — elle kontrol önerilir"
                chip_icon = ft.icons.INFO_OUTLINE
            else:
                chip_bg = "#334155"
                chip_fg = ft.colors.GREY_300
                chip_text = "Şart eşleşmedi"
                chip_icon = ft.icons.BLOCK

            info_controls.append(
                ft.Container(
                    content=ft.Row(
                        [
                            ft.Icon(chip_icon, size=14, color=chip_fg),
                            ft.Text(
                                chip_text,
                                size=11,
                                color=chip_fg,
                                weight=ft.FontWeight.W_600,
                                expand=True,
                            ),
                        ],
                        spacing=6,
                    ),
                    bgcolor=chip_bg,
                    padding=ft.padding.symmetric(horizontal=10, vertical=5),
                    border_radius=8,
                )
            )

        badges_row = ft.Row(
            [*(build_category_chip(cat) for cat in subcategories), status_badge],
            wrap=True,
            spacing=6,
            run_spacing=6,
        )

        action_buttons = [
            ft.ElevatedButton(
                "İlana Git",
                icon=ft.icons.LINK,
                url=link,
                expand=True,
                height=40,
                style=ft.ButtonStyle(
                    color=accent_color,
                    bgcolor="#0F172A",
                    padding=ft.padding.symmetric(horizontal=10, vertical=8),
                    shape=ft.RoundedRectangleBorder(radius=8),
                ),
            )
        ]
        if rg_pdf_url and rg_pdf_url != link:
            action_buttons.append(
                ft.OutlinedButton(
                    "RG PDF",
                    icon=ft.icons.PICTURE_AS_PDF,
                    url=rg_pdf_url,
                    expand=True,
                    height=40,
                    style=ft.ButtonStyle(
                        color=ft.colors.CYAN_300,
                        padding=ft.padding.symmetric(horizontal=10, vertical=8),
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                )
            )

        return ft.Card(
            elevation=4,
            color="#1E293B",
            content=ft.Container(
                padding=14,
                content=ft.Column(
                    [
                        ft.ListTile(
                            leading=ft.Icon(card_icon, color=accent_color, size=28),
                            title=ft.Text(title, weight=ft.FontWeight.BOLD, size=14),
                            subtitle=ft.Text(subtitle_text, color=ft.colors.GREY_400, size=12),
                            content_padding=0,
                        ),
                        *info_controls,
                        badges_row,
                        ft.Divider(height=1, color="#334155"),
                        ft.Row(
                            [
                                viewed_checkbox,
                                decision_dropdown,
                            ],
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Row(
                            action_buttons,
                            spacing=8,
                        ),
                    ],
                    spacing=8,
                ),
            ),
        )

    def build_section_header(title: str, count: int, icon_name: str, color: str) -> ft.Container:
        return ft.Container(
            padding=ft.padding.only(left=4, right=4, top=6, bottom=2),
            content=ft.Row(
                [
                    ft.Icon(icon_name, size=17, color=color),
                    ft.Text(f"{title} ({count})", size=13, weight=ft.FontWeight.BOLD, color=color),
                ],
                spacing=6,
            ),
        )

    def build_filter_chip(label: str, key: str, count: int, is_selected: bool, on_select):
        return ft.Container(
            content=ft.Text(
                f"{label} ({count})",
                size=12,
                weight=ft.FontWeight.BOLD if is_selected else ft.FontWeight.W_500,
                color=ft.colors.WHITE if is_selected else ft.colors.GREY_300,
            ),
            bgcolor=ft.colors.INDIGO_600 if is_selected else "#1E293B",
            border=ft.border.all(1, ft.colors.INDIGO_400 if is_selected else "#334155"),
            border_radius=16,
            padding=ft.padding.symmetric(horizontal=12, vertical=6),
            on_click=lambda e, k=key: on_select(k),
        )

    def render_civil_section(section: str):
        ads = last_results["civil_suitable" if section == "suitable" else "civil_unsuitable"]
        target_list = suitable_list if section == "suitable" else unsuitable_list
        filter_row = suitable_filter_row if section == "suitable" else unsuitable_filter_row
        selected = active_filters[section]

        count_4b = sum(1 for ad in ads if "4/B" in (ad.get("subcategories") or []))
        count_mahalli = sum(1 for ad in ads if "Mahalli" in (ad.get("subcategories") or []))
        count_diger = sum(1 for ad in ads if "Diğer" in (ad.get("subcategories") or []))

        if selected == "Diğer" and count_diger == 0:
            selected = "Tümü"
            active_filters[section] = "Tümü"

        def on_filter_select(new_key: str):
            active_filters[section] = new_key
            render_civil_section(section)
            page.update()

        chips = [
            build_filter_chip("Tümü", "Tümü", len(ads), selected == "Tümü", on_filter_select),
            build_filter_chip("4/B", "4/B", count_4b, selected == "4/B", on_filter_select),
            build_filter_chip("Mahalli", "Mahalli", count_mahalli, selected == "Mahalli", on_filter_select),
        ]
        if count_diger > 0:
            chips.append(build_filter_chip("Diğer", "Diğer", count_diger, selected == "Diğer", on_filter_select))

        filter_row.controls.clear()
        filter_row.controls.extend(chips)

        target_list.controls.clear()
        if not ads:
            empty_msg = (
                "Şu an İlköğretim Matematik Öğretmenliği veya herhangi bir lisans şartına uyan memur/4B/Mahalli ilanı bulunamadı."
                if section == "suitable"
                else "Uygun olmayan memur/4B/Mahalli ilanı bulunamadı."
            )
            target_list.controls.append(ft.Text(empty_msg, color=ft.colors.GREY_400))
            return

        if selected == "Tümü":
            for grp_key, grp_title, grp_icon, grp_color in GROUP_TITLES:
                grp_ads = [ad for ad in ads if ad.get("group") == grp_key]
                if not grp_ads:
                    continue
                target_list.controls.append(build_section_header(grp_title, len(grp_ads), grp_icon, grp_color))
                for ad in grp_ads:
                    target_list.controls.append(create_ad_card(ad, section))
        else:
            filtered = [ad for ad in ads if selected in (ad.get("subcategories") or [])]
            if not filtered:
                target_list.controls.append(
                    ft.Text(f"Bu kısımda {selected} kategorisinde ilan bulunamadı.", color=ft.colors.GREY_400)
                )
            else:
                for ad in filtered:
                    target_list.controls.append(create_ad_card(ad, section))

    suitable_tab_body = ft.Column(
        [
            ft.Container(
                content=suitable_filter_row,
                padding=ft.padding.only(left=15, right=15, top=10, bottom=4),
            ),
            suitable_list,
        ],
        expand=True,
        spacing=0,
    )

    unsuitable_tab_body = ft.Column(
        [
            ft.Container(
                content=unsuitable_filter_row,
                padding=ft.padding.only(left=15, right=15, top=10, bottom=4),
            ),
            unsuitable_list,
        ],
        expand=True,
        spacing=0,
    )

    tab_suitable = ft.Tab(text="Bana Uygun", icon=ft.icons.VERIFIED, content=suitable_tab_body)
    tab_unsuitable = ft.Tab(text="Uygun Olmayan", icon=ft.icons.BLOCK, content=unsuitable_tab_body)
    tab_university = ft.Tab(text="Üniversite", icon=ft.icons.SCHOOL, content=university_list)

    tabs = ft.Tabs(
        selected_index=0,
        scrollable=True,
        animation_duration=300,
        unselected_label_color=ft.colors.GREY_500,
        label_color=ft.colors.WHITE,
        indicator_color=ft.colors.INDIGO_400,
        tabs=[tab_suitable, tab_unsuitable, tab_university],
        expand=True,
    )

    def set_scan_button_loading(message: str):
        scan_btn.content = ft.Row(
            [
                ft.ProgressRing(width=18, height=18, color=ft.colors.WHITE),
                ft.Text(message, weight=ft.FontWeight.BOLD, size=13),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
        )
        scan_btn.disabled = True
        page.update()

    def run_scan_worker():
        try:
            result = fetch_all_ads(progress_cb=set_scan_button_loading)
            last_results["civil_suitable"] = result["civil_suitable"]
            last_results["civil_unsuitable"] = result["civil_unsuitable"]
            last_results["university_suitable"] = result["university_suitable"]
            stats = result["stats"]

            render_civil_section("suitable")
            render_civil_section("unsuitable")

            university_list.controls.clear()
            for ad in last_results["university_suitable"]:
                university_list.controls.append(create_ad_card(ad, "university"))
            if not last_results["university_suitable"]:
                university_list.controls.append(
                    ft.Text(
                        "Şu an kriterlerinize uygun Araştırma Görevlisi veya Öğretim Görevlisi ilanı bulunamadı.",
                        color=ft.colors.GREY_400,
                    )
                )

            tab_suitable.text = f"Bana Uygun ({len(last_results['civil_suitable'])})"
            tab_unsuitable.text = f"Uygun Olmayan ({len(last_results['civil_unsuitable'])})"
            tab_university.text = f"Üniversite ({len(last_results['university_suitable'])})"

            snack_msg = (
                f"Tarama tamamlandı! Uygun: {len(last_results['civil_suitable'])}, "
                f"Uygun Olmayan: {len(last_results['civil_unsuitable'])}, "
                f"Üniversite: {len(last_results['university_suitable'])} "
                f"({stats['rg_pdfs_analyzed']} PDF incelendi)"
            )
            page.snack_bar = ft.SnackBar(ft.Text(snack_msg), bgcolor=ft.colors.GREEN_800)
            page.snack_bar.open = True
        except Exception as ex:
            page.snack_bar = ft.SnackBar(ft.Text(f"Tarama sırasında hata: {ex}"), bgcolor=ft.colors.RED_800)
            page.snack_bar.open = True
        finally:
            scan_btn.content = ft.Row(
                [ft.Icon(ft.icons.RADAR), ft.Text("İlanları Yenile", weight=ft.FontWeight.BOLD)],
                alignment=ft.MainAxisAlignment.CENTER,
            )
            scan_btn.disabled = False
            page.update()

    def scan_ads(e):
        set_scan_button_loading("İlanlar Taranıyor...")
        threading.Thread(target=run_scan_worker, daemon=True).start()

    scan_btn = ft.ElevatedButton(
        content=ft.Row(
            [ft.Icon(ft.icons.RADAR), ft.Text("İlanları Tara", weight=ft.FontWeight.BOLD)],
            alignment=ft.MainAxisAlignment.CENTER,
        ),
        width=330,
        height=50,
        style=ft.ButtonStyle(
            bgcolor=ft.colors.INDIGO_600,
            color=ft.colors.WHITE,
            shape=ft.RoundedRectangleBorder(radius=25),
        ),
        on_click=scan_ads,
    )

    header = ft.Container(
        padding=ft.padding.only(left=18, right=18, top=18, bottom=10),
        content=ft.Row(
            [
                ft.Container(
                    width=52,
                    height=52,
                    bgcolor="#172554",
                    border_radius=16,
                    alignment=ft.alignment.center,
                    content=ft.Icon(ft.icons.RADAR, color="#67E8F9", size=34),
                ),
                ft.Column(
                    [
                        ft.Text("KARİYER RADARI", size=18, weight=ft.FontWeight.BOLD, color=ft.colors.WHITE),
                        ft.Text(
                            "4/B, Mahalli, Resmî Gazete ve Üniversite İlanları",
                            size=11,
                            color=ft.colors.BLUE_200,
                        ),
                    ],
                    spacing=2,
                ),
            ],
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )

    page.add(
        header,
        tabs,
        ft.Container(
            content=scan_btn,
            alignment=ft.alignment.center,
            padding=ft.padding.only(left=16, right=16, top=10, bottom=16),
        ),
    )


if __name__ == "__main__":
    ft.app(target=main)
