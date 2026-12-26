"""
F5 – Sinh báo cáo tổng hợp Word (.docx, font Times New Roman, biểu đồ matplotlib cùng bảng màu)
và xuất dữ liệu kết quả CSV (UTF-8 BOM mở trực tiếp bằng Excel).
"""
from __future__ import annotations

import io
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from app.predictor import LABELS

SENTIMENT_COLORS = {
    LABELS["cam_xuc"][0]: "#c0392b",  # Tiêu cực
    LABELS["cam_xuc"][1]: "#7f8c8d",  # Trung tính
    LABELS["cam_xuc"][2]: "#2e8b57",  # Tích cực
}
ACCENT_RGB = RGBColor(0x1F, 0x4E, 0x79)
NEG_RGB = RGBColor(0xC0, 0x39, 0x2B)
MUTED_RGB = RGBColor(0x5B, 0x68, 0x77)


def _fmt_vi_pct(val: float) -> str:
    return f"{val:.1f}%".replace(".", ",")


def _fmt_vi_int(val: int) -> str:
    return f"{int(val):,}".replace(",", ".")


def _set_font(run, size: int = 12, bold: bool = False, italic: bool = False, color: RGBColor | None = None):
    run.font.name = "Times New Roman"
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        from docx.oxml import OxmlElement
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), "Times New Roman")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color


def _add_heading_vi(doc: Document, text: str, level: int = 1):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(text)
    _set_font(run, size=14 if level == 1 else 12, bold=True, color=ACCENT_RGB)
    return p


def _add_para_vi(doc: Document, text: str, bold: bool = False, italic: bool = False, color: RGBColor | None = None):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(text)
    _set_font(run, size=12, bold=bold, italic=italic, color=color)
    return p


def _style_table(table, headers: list[str], rows: list[list[str]]):
    table.style = "Table Grid"
    hdr_cells = table.rows[0].cells
    for idx, h in enumerate(headers):
        p = hdr_cells[idx].paragraphs[0]
        r = p.add_run(str(h))
        _set_font(r, size=11, bold=True, color=ACCENT_RGB)
    for row_vals in rows:
        cells = table.add_row().cells
        for idx, val in enumerate(row_vals):
            p = cells[idx].paragraphs[0]
            r = p.add_run(str(val))
            _set_font(r, size=11)


def _plot_topic_stacked_png(theo_chu_de: dict) -> io.BytesIO:
    topics = LABELS["chu_de"]
    sentiments = LABELS["cam_xuc"]
    totals = [sum(theo_chu_de.get(cd, {}).get(cx, 0) for cx in sentiments) for cd in topics]

    fig, ax = plt.subplots(figsize=(7.2, 3.2), dpi=160)
    y_pos = list(range(len(topics)))
    lefts = [0.0] * len(topics)

    for cx in sentiments:
        vals = [
            (theo_chu_de.get(cd, {}).get(cx, 0) / totals[i] * 100.0) if totals[i] > 0 else 0.0
            for i, cd in enumerate(topics)
        ]
        bars = ax.barh(y_pos, vals, left=lefts, label=cx, color=SENTIMENT_COLORS[cx], height=0.55)
        for idx, (bar, v) in enumerate(zip(bars, vals)):
            if v >= 9.0:
                ax.text(
                    lefts[idx] + v / 2.0,
                    bar.get_y() + bar.get_height() / 2.0,
                    f"{v:.0f}%",
                    va="center",
                    ha="center",
                    color="white",
                    fontsize=8.5,
                    fontweight="bold",
                )
        lefts = [l + v for l, v in zip(lefts, vals)]

    ax.set_yticks(y_pos)
    ax.set_yticklabels(topics, fontsize=9.5)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Tỉ lệ (%)", fontsize=9.5)
    ax.set_title("Tỉ lệ cảm xúc theo chủ đề", fontsize=11, fontweight="bold", color="#1f4e79")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=3, frameon=False, fontsize=9)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def _plot_semester_trend_png(trend: list[dict]) -> io.BytesIO:
    fig, ax = plt.subplots(figsize=(7.2, 3.2), dpi=160)
    sems = [d["hoc_ky"] for d in trend]
    totals = [d["ti_le_tieu_cuc"] for d in trend]
    ax.plot(sems, totals, marker="o", linewidth=2.5, color="#1f4e79", label="Tổng tỉ lệ tiêu cực")

    topic_colors = ["#c0392b", "#2e8b57", "#8e44ad", "#d35400"]
    for idx, cd in enumerate(LABELS["chu_de"]):
        ys = [d["theo_chu_de"].get(cd) for d in trend]
        if any(y is not None for y in ys):
            ax.plot(
                sems,
                [y if y is not None else float("nan") for y in ys],
                marker="s",
                linewidth=1.4,
                linestyle="--",
                color=topic_colors[idx % len(topic_colors)],
                label=cd,
            )

    ax.set_ylim(0, 100)
    ax.set_ylabel("Tỉ lệ tiêu cực (%)", fontsize=9.5)
    ax.set_title("Xu hướng tỉ lệ tiêu cực theo học kỳ", fontsize=11, fontweight="bold", color="#1f4e79")
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3, frameon=False, fontsize=8.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


def build_report_docx(dashboard: dict, issues_data: dict) -> bytes:
    """Sinh tệp báo cáo Word (.docx) đầy đủ 6 mục và trả về bytes."""
    doc = Document()

    # Thiết lập font mặc định Times New Roman cho Normal
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(12)

    # Tiêu đề báo cáo
    app_p = doc.add_paragraph()
    app_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    app_p.paragraph_format.space_after = Pt(2)
    r_app = app_p.add_run("Phân tích phản hồi sinh viên")
    _set_font(r_app, size=12, bold=True, color=MUTED_RGB)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_title = title_p.add_run("BÁO CÁO TỔNG HỢP PHÂN TÍCH PHẢN HỒI SINH VIÊN")
    _set_font(r_title, size=16, bold=True, color=ACCENT_RGB)

    if dashboard.get("la_du_lieu_demo"):
        warn_p = doc.add_paragraph()
        warn_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_warn = warn_p.add_run("⚠ Dữ liệu minh họa – không phải khảo sát thật")
        _set_font(r_warn, size=11, bold=True, italic=True, color=NEG_RGB)

    # 1. Thông tin chung
    _add_heading_vi(doc, "1. Thông tin chung", level=1)
    tq = dashboard["tong_quan"]
    bo_loc = dashboard.get("bo_loc_ap_dung") or {}
    bo_loc_str = ", ".join(f"{k}: {v}" for k, v in bo_loc.items() if k != "che_do") or "Không lọc (toàn bộ dữ liệu)"
    che_do_str = "Theo ý (sau tách câu nhiều ý)" if tq.get("che_do") == "y" else "Theo câu phản hồi"
    mo_hinh = dashboard.get("mo_hinh") or {}
    mo_hinh_str = f"Cảm xúc: {mo_hinh.get('cam_xuc', 'N/A')} | Chủ đề: {mo_hinh.get('chu_de', 'N/A')}"
    now_str = datetime.now().strftime("%d/%m/%Y %H:%M")

    info_rows = [
        ["Tên tệp khảo sát", dashboard.get("ten_tep", "")],
        ["Thời gian xuất báo cáo", now_str],
        ["Tổng số dòng / hợp lệ / bỏ qua", f"{_fmt_vi_int(tq['so_dong'])} / {_fmt_vi_int(tq['so_dong_hop_le'])} / {_fmt_vi_int(tq['so_dong_bo_qua'])}"],
        ["Số ý kiến trong phạm vi báo cáo", f"{_fmt_vi_int(tq['so_y_kien'])} ({che_do_str})"],
        ["Bộ lọc đang áp dụng", bo_loc_str],
        ["Mô hình sử dụng", mo_hinh_str],
    ]
    tbl_info = doc.add_table(rows=1, cols=2)
    _style_table(tbl_info, ["Hạng mục", "Nội dung"], info_rows)

    # 2. Tổng quan cảm xúc và biểu đồ theo chủ đề
    _add_heading_vi(doc, "2. Tổng quan cảm xúc và phân bố theo chủ đề", level=1)
    cx_rows = [
        [
            cx,
            _fmt_vi_int(tq["cam_xuc_dem"].get(cx, 0)),
            _fmt_vi_pct(tq["cam_xuc_ti_le"].get(cx, 0.0)),
        ]
        for cx in LABELS["cam_xuc"]
    ]
    tbl_cx = doc.add_table(rows=1, cols=3)
    _style_table(tbl_cx, ["Nhãn cảm xúc", "Số lượng", "Tỉ lệ"], cx_rows)

    doc.add_paragraph()
    chart_topic_buf = _plot_topic_stacked_png(dashboard["theo_chu_de"])
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.add_run().add_picture(chart_topic_buf, width=Inches(6.2))

    # 3. Vấn đề nổi bật và điểm mạnh theo chủ đề
    _add_heading_vi(doc, "3. Vấn đề nổi bật và điểm mạnh theo chủ đề", level=1)
    for sec_key, sec_title in (
        ("van_de_noi_bat", "3.1. Vấn đề nổi bật cần cải thiện (từ ý kiến Tiêu cực)"),
        ("diem_manh", "3.2. Điểm mạnh được sinh viên ghi nhận (từ ý kiến Tích cực)"),
    ):
        _add_heading_vi(doc, sec_title, level=2)
        topic_map = (issues_data or {}).get(sec_key) or {}
        any_found = False
        for cd in LABELS["chu_de"]:
            items = topic_map.get(cd) or []
            if not items:
                continue
            any_found = True
            _add_para_vi(doc, f"Chủ đề: {cd}", bold=True)
            for it in items:
                _add_para_vi(
                    doc,
                    f"• {it['hien_thi']} — {_fmt_vi_int(it['so_luot_nhac'])} lượt nhắc ({_fmt_vi_pct(it['ti_le_phan_tram'])})",
                    bold=False,
                )
                for ex in (it.get("cau_tieu_bieu") or [])[:3]:
                    _add_para_vi(
                        doc,
                        f"    – \"{ex['y_kien']}\" (độ tin cậy {_fmt_vi_pct(ex['xac_suat'] * 100)})",
                        italic=True,
                        color=MUTED_RGB,
                    )
        if not any_found:
            _add_para_vi(doc, "Chưa có cụm từ nào đạt ngưỡng tần suất tối thiểu trong phạm vi lọc.", italic=True, color=MUTED_RGB)

    # 4. Bảng giảng viên / học phần và danh sách cảnh báo
    _add_heading_vi(doc, "4. Xếp hạng giảng viên, học phần và danh sách cảnh báo", level=1)
    min_n = dashboard.get("nguong", {}).get("min_n", 10)

    for key, label in (("xep_hang_giang_vien", "Giảng viên"), ("xep_hang_hoc_phan", "Học phần")):
        ranks = dashboard.get(key) or []
        if ranks:
            _add_heading_vi(doc, f"Bảng thống kê theo {label} (ngưỡng tối thiểu {min_n} ý kiến)", level=2)
            r_rows = []
            for r in ranks[:25]:
                if r["du_du_lieu"]:
                    r_rows.append([
                        r["ten"],
                        _fmt_vi_int(r["so_y_kien"]),
                        _fmt_vi_pct(r["ti_le_tich_cuc"]),
                        _fmt_vi_pct(r["ti_le_tieu_cuc"]),
                    ])
                else:
                    r_rows.append([r["ten"], _fmt_vi_int(r["so_y_kien"]), "Chưa đủ dữ liệu", "Chưa đủ dữ liệu"])
            tbl_r = doc.add_table(rows=1, cols=4)
            _style_table(tbl_r, [label, "Số ý kiến", "Tỉ lệ tích cực", "Tỉ lệ tiêu cực"], r_rows)

    _add_heading_vi(doc, "Danh sách cảnh báo cần lưu ý", level=2)
    alerts = dashboard.get("canh_bao") or []
    if alerts:
        for a in alerts:
            _add_para_vi(
                doc,
                f"• [{a['loai_doi_tuong']}] {a['ten']}: {a['ly_do']} (căn cứ {_fmt_vi_int(a['so_y_kien'])} ý kiến).",
                color=NEG_RGB,
            )
    else:
        _add_para_vi(doc, "Không ghi nhận cảnh báo nào theo ngưỡng hiện hành.", italic=True, color=MUTED_RGB)

    # 5. Xu hướng theo học kỳ
    _add_heading_vi(doc, "5. Xu hướng theo học kỳ", level=1)
    trend = dashboard.get("xu_huong_hoc_ky") or []
    if len(trend) >= 2:
        t_rows = [
            [d["hoc_ky"], _fmt_vi_int(d["so_y_kien"]), _fmt_vi_pct(d["ti_le_tieu_cuc"])]
            for d in trend
        ]
        tbl_t = doc.add_table(rows=1, cols=3)
        _style_table(tbl_t, ["Học kỳ", "Số ý kiến", "Tỉ lệ tiêu cực"], t_rows)
        doc.add_paragraph()
        trend_buf = _plot_semester_trend_png(trend)
        p_tr = doc.add_paragraph()
        p_tr.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_tr.add_run().add_picture(trend_buf, width=Inches(6.2))
    else:
        _add_para_vi(doc, "Dữ liệu hiện tại không có từ 2 học kỳ trở lên để vẽ xu hướng.", italic=True, color=MUTED_RGB)

    # 6. Ghi chú phương pháp
    _add_heading_vi(doc, "6. Ghi chú phương pháp", level=1)
    _add_para_vi(
        doc,
        "• Mô hình phân loại: Hệ thống sử dụng mô hình học máy huấn luyện trên bộ dữ liệu UIT-VSFC "
        f"({mo_hinh_str}), kết hợp quy trình tiền xử lý tiếng Việt 7 bước (chuẩn hóa Unicode, dấu thanh, "
        "viết tắt và tách từ underthesea).",
    )
    _add_para_vi(
        doc,
        f"• Ý nghĩa nhãn: Cảm xúc gồm {', '.join(LABELS['cam_xuc'])}; "
        f"Chủ đề gồm {', '.join(LABELS['chu_de'])}.",
    )
    _add_para_vi(
        doc,
        "• Lưu ý sử dụng: Kết quả phân loại tự động và trích vấn đề nổi bật mang tính tham khảo nhằm hỗ trợ "
        "cán bộ khảo sát tổng hợp nhanh; cần đối chiếu với câu phản hồi gốc trước khi đưa ra quyết định quản lý.",
        italic=True,
    )

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def build_export_csv(units: pd.DataFrame) -> bytes:
    """Xuất bảng kết quả đã lọc sang CSV UTF-8 có BOM để mở trực tiếp trên Excel."""
    cols = [
        ("y_kien", "Ý kiến phản hồi"),
        ("giang_vien", "Giảng viên"),
        ("hoc_phan", "Học phần"),
        ("khoa", "Khoa/Bộ môn"),
        ("hoc_ky", "Học kỳ"),
        ("cam_xuc", "Cảm xúc"),
        ("cam_xuc_do_tin_cay", "Độ tin cậy cảm xúc"),
        ("chu_de", "Chủ đề"),
        ("chu_de_do_tin_cay", "Độ tin cậy chủ đề"),
        ("nhieu_y", "Nhiều ý"),
    ]
    export_df = pd.DataFrame()
    for src, dst in cols:
        if src in units.columns:
            if src == "nhieu_y":
                export_df[dst] = units[src].astype(str).str.lower().isin(("true", "1", "yes")).map({True: "Có", False: "Không"})
            else:
                export_df[dst] = units[src]
        else:
            export_df[dst] = ""
    buf = io.StringIO()
    export_df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")
