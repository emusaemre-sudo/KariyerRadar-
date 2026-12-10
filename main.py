import json
import threading
import flet as ft

from scraper import fetch_all_ads


def main(page: ft.Page):
    page.title = "Kariyer Radarı"
    page.theme_mode = ft.ThemeMode.DARK
    page.window_width = 430
    page.window_height = 840
    page.padding = 0
    page.bgcolor = "#0F172A"

    suitable_list = ft.ListView(expand=True, spacing=10, padding=15)
    unsuitable_list = ft.ListView(expand=True, spacing=10, padding=15)
    university_list = ft.ListView(expand=True, spacing=10, padding=15)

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

    def create_ad_card(ad: dict, section: str) -> ft.Card:
        title = ad["title"]
        source = ad["source"]
        link = ad["link"]
        rg_pdf_url = ad.get("rg_pdf_url", "")
        deadline = ad.get("deadline", "")
        match_reason = ad.get("match_reason", "")
        match_snippet = ad.get("match_snippet", "")
        needs_manual_check = bool(ad.get("needs_manual_check", False))

        if section == "suitable":
            accent_color = ft.colors.GREEN_400
            card_icon = ft.icons.VERIFIED
        elif section == "university":
            accent_color = ft.colors.BLUE_400
            card_icon = ft.icons.SCHOOL
        else:
            accent_color = ft.colors.AMBER_300 if needs_manual_check else ft.colors.GREY_400
            card_icon = ft.icons.WORK

        saved = ad_statuses.get(link, {})
        viewed_value = bool(saved.get("viewed", False))
        decision_value = saved.get("decision", "Karar bekliyor")

        status_badge = ft.Container(
            content=ft.Text(decision_value, size=11, color=ft.colors.WHITE, weight=ft.FontWeight.BOLD),
            bgcolor=decision_color(decision_value),
            padding=ft.padding.symmetric(horizontal=10, vertical=6),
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
            width=185,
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
                            ft.Text(match_reason, size=12, color=ft.colors.GREEN_200, weight=ft.FontWeight.BOLD),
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
                            ft.Text(chip_text, size=11, color=chip_fg, weight=ft.FontWeight.W_600),
                        ],
                        spacing=6,
                    ),
                    bgcolor=chip_bg,
                    padding=ft.padding.symmetric(horizontal=10, vertical=5),
                    border_radius=8,
                )
            )

        action_buttons = [
            ft.ElevatedButton(
                "İlana Git",
                icon=ft.icons.LINK,
                url=link,
                style=ft.ButtonStyle(
                    color=accent_color,
                    bgcolor="#0F172A",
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
                    style=ft.ButtonStyle(
                        color=ft.colors.CYAN_300,
                        shape=ft.RoundedRectangleBorder(radius=8),
                    ),
                )
            )

        return ft.Card(
            elevation=4,
            color="#1E293B",
            content=ft.Container(
                padding=15,
                content=ft.Column(
                    [
                        ft.ListTile(
                            leading=ft.Icon(card_icon, color=accent_color, size=30),
                            title=ft.Text(title, weight=ft.FontWeight.BOLD, size=14),
                            subtitle=ft.Text(subtitle_text, color=ft.colors.GREY_400, size=12),
                            content_padding=0,
                        ),
                        *info_controls,
                        ft.Divider(height=1, color="#334155"),
                        ft.Row(
                            [
                                viewed_checkbox,
                                decision_dropdown,
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        ft.Row(
                            [
                                status_badge,
                                ft.Row(action_buttons, spacing=6),
                            ],
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    ],
                    spacing=8,
                ),
            ),
        )

    tab_suitable = ft.Tab(text="Bana Uygun", icon=ft.icons.VERIFIED, content=suitable_list)
    tab_unsuitable = ft.Tab(text="Uygun Olmayan", icon=ft.icons.BLOCK, content=unsuitable_list)
    tab_university = ft.Tab(text="Üniversite", icon=ft.icons.SCHOOL, content=university_list)

    tabs = ft.Tabs(
        selected_index=0,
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
            civil_suitable = result["civil_suitable"]
            civil_unsuitable = result["civil_unsuitable"]
            university_suitable = result["university_suitable"]
            stats = result["stats"]

            suitable_list.controls.clear()
            unsuitable_list.controls.clear()
            university_list.controls.clear()

            for ad in civil_suitable:
                suitable_list.controls.append(create_ad_card(ad, "suitable"))
            for ad in civil_unsuitable:
                unsuitable_list.controls.append(create_ad_card(ad, "unsuitable"))
            for ad in university_suitable:
                university_list.controls.append(create_ad_card(ad, "university"))

            if not civil_suitable:
                suitable_list.controls.append(
                    ft.Text(
                        "Şu an İlköğretim Matematik Öğretmenliği veya herhangi bir lisans şartına uyan memur/4B ilanı bulunamadı.",
                        color=ft.colors.GREY_400,
                    )
                )
            if not civil_unsuitable:
                unsuitable_list.controls.append(
                    ft.Text("Uygun olmayan memur/4B ilanı bulunamadı.", color=ft.colors.GREY_400)
                )
            if not university_suitable:
                university_list.controls.append(
                    ft.Text(
                        "Şu an İlköğretim Matematik Öğretmenliği şartı içeren üniversite ilanı bulunamadı.",
                        color=ft.colors.GREY_400,
                    )
                )

            tab_suitable.text = f"Bana Uygun ({len(civil_suitable)})"
            tab_unsuitable.text = f"Uygun Olmayan ({len(civil_unsuitable)})"
            tab_university.text = f"Üniversite ({len(university_suitable)})"

            snack_msg = (
                f"Tarama tamamlandı! Uygun: {len(civil_suitable)}, "
                f"Uygun Olmayan: {len(civil_unsuitable)}, "
                f"Üniversite: {len(university_suitable)} "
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
                            "4/B, KPSS-B, Resmî Gazete ve Üniversite İlanları",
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

