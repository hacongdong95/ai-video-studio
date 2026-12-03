import json
from copy import deepcopy
from pathlib import Path

from .config import ROOT

PRESETS_FILE = ROOT / "channel_presets.json"

DEFAULT_PRESETS_DATA = {
    "active_default_channel": "Gia Đình Sudo (Review Ấm Áp)",
    "channels": {
        "Gia Đình Sudo (Review Ấm Áp)": {
            "brand_tags_w": "#giadinhsudo #review",
            "blocked_tags_w": "#tiktokshop",
            "eq_preset_w": "TikTok Review (Sáng & Nổi bật)",
            "enable_sfx_w": True,
            "enable_sub_w": True,
            "sub_style_w": "Karaoke tô màu từ (CapCut)",
            "sub_pos_preset_w": "Vùng an toàn TikTok (70%)",
            "sub_y_ratio_w": 0.70,
            "sub_align_w": "Giữa",
            "sub_words_w": 5,
            "sub_scale_w": 1.0,
            "sub_stroke_width_w": 4,
            "sub_uppercase_w": True,
            "sub_text_color_w": "#FFFFFF",
            "sub_highlight_color_w": "#FFE600",
            "sub_stroke_color_w": "#000000",
            "sub_box_bg_w": True,
            "sub_box_color_w": "#000000",
            "sub_box_opacity_w": 0.58,
            "hook_duration_w": 4.0,
            "hook_y_ratio_w": 0.11,
            "hook_bg_color_w": "#FFD700",
            "hook_fg_color_w": "#111111",
            "hook_border_w": True,
            "deal_position_w": "Góc trên phải",
            "deal_bg_color_w": "#E5232D",
            "deal_fg_color_w": "#FFFFFF",
            "enable_cta_w": True,
            "cta_text_val": "BẤM GIỎ HÀNG GÓC TRÁI!",
            "cta_duration_w": 5.0,
            "cta_color_w": "#FF2D55",
            "cta_y_ratio_w": 0.80,
            "cta_bounce_w": True,
            "watermark_text_w": "@giadinhsudo",
            "watermark_style_w": "Thẻ kính bo góc (Glass Tag)",
            "watermark_position_w": "Góc trên trái",
            "watermark_opacity_w": 0.75,
            "watermark_scale_w": 1.0,
            "watermark_color_w": "#FFFFFF",
            "progress_bar_w": True,
            "progress_position_w": "Trên cùng",
            "progress_color_w": "#FFE600",
        },
        "Săn Deal FOMO (Đỏ – Vàng Nổi Bật)": {
            "brand_tags_w": "#sandeal #giadinhsudo",
            "blocked_tags_w": "#tiktokshop",
            "eq_preset_w": "TikTok Review (Sáng & Nổi bật)",
            "enable_sfx_w": True,
            "enable_sub_w": True,
            "sub_style_w": "Karaoke khung nền từ (Pop Box)",
            "sub_pos_preset_w": "Vùng an toàn TikTok (70%)",
            "sub_y_ratio_w": 0.68,
            "sub_align_w": "Giữa",
            "sub_words_w": 4,
            "sub_scale_w": 1.05,
            "sub_stroke_width_w": 4,
            "sub_uppercase_w": True,
            "sub_text_color_w": "#FFFFFF",
            "sub_highlight_color_w": "#FFE600",
            "sub_stroke_color_w": "#000000",
            "sub_box_bg_w": True,
            "sub_box_color_w": "#111111",
            "sub_box_opacity_w": 0.65,
            "hook_duration_w": 4.5,
            "hook_y_ratio_w": 0.10,
            "hook_bg_color_w": "#E5232D",
            "hook_fg_color_w": "#FFFFFF",
            "hook_border_w": True,
            "deal_position_w": "Góc trên phải",
            "deal_bg_color_w": "#FFCC00",
            "deal_fg_color_w": "#111111",
            "enable_cta_w": True,
            "cta_text_val": "CHỐT DEAL NGAY KẺO HẾT!",
            "cta_duration_w": 5.5,
            "cta_color_w": "#E5232D",
            "cta_y_ratio_w": 0.80,
            "cta_bounce_w": True,
            "watermark_text_w": "@giadinhsudo",
            "watermark_style_w": "Chữ viền mờ",
            "watermark_position_w": "Góc trên trái",
            "watermark_opacity_w": 0.65,
            "watermark_scale_w": 1.0,
            "watermark_color_w": "#FFE600",
            "progress_bar_w": True,
            "progress_position_w": "Trên cùng",
            "progress_color_w": "#FF2D55",
        },
        "Thời Trang Tối Giản (Trắng – Đen Sang)": {
            "brand_tags_w": "#thoitrang #giadinhsudo",
            "blocked_tags_w": "#tiktokshop",
            "eq_preset_w": "Kể chuyện (Mềm mại & Dễ nghe)",
            "enable_sfx_w": False,
            "enable_sub_w": True,
            "sub_style_w": "Karaoke tô màu từ (CapCut)",
            "sub_pos_preset_w": "Vùng an toàn TikTok (70%)",
            "sub_y_ratio_w": 0.72,
            "sub_align_w": "Giữa",
            "sub_words_w": 5,
            "sub_scale_w": 0.95,
            "sub_stroke_width_w": 3,
            "sub_uppercase_w": False,
            "sub_text_color_w": "#FFFFFF",
            "sub_highlight_color_w": "#50FFB4",
            "sub_stroke_color_w": "#000000",
            "sub_box_bg_w": False,
            "sub_box_color_w": "#000000",
            "sub_box_opacity_w": 0.35,
            "hook_duration_w": 3.5,
            "hook_y_ratio_w": 0.12,
            "hook_bg_color_w": "#FFFFFF",
            "hook_fg_color_w": "#111111",
            "hook_border_w": False,
            "deal_position_w": "Góc trên phải",
            "deal_bg_color_w": "#111111",
            "deal_fg_color_w": "#FFFFFF",
            "enable_cta_w": True,
            "cta_text_val": "XEM MẪU TRONG GIỎ HÀNG",
            "cta_duration_w": 4.5,
            "cta_color_w": "#111111",
            "cta_y_ratio_w": 0.80,
            "cta_bounce_w": False,
            "watermark_text_w": "@giadinhsudo",
            "watermark_style_w": "Thẻ kính bo góc (Glass Tag)",
            "watermark_position_w": "Góc trên trái",
            "watermark_opacity_w": 0.70,
            "watermark_scale_w": 0.95,
            "watermark_color_w": "#FFFFFF",
            "progress_bar_w": True,
            "progress_position_w": "Dưới cùng",
            "progress_color_w": "#FFFFFF",
        },
    },
    "sections": {
        "subtitle": {
            "CapCut Vàng Nổi Bật": {
                "enable_sub_w": True,
                "sub_style_w": "Karaoke tô màu từ (CapCut)",
                "sub_pos_preset_w": "Vùng an toàn TikTok (70%)",
                "sub_y_ratio_w": 0.70,
                "sub_align_w": "Giữa",
                "sub_words_w": 5,
                "sub_scale_w": 1.0,
                "sub_stroke_width_w": 4,
                "sub_uppercase_w": True,
                "sub_text_color_w": "#FFFFFF",
                "sub_highlight_color_w": "#FFE600",
                "sub_stroke_color_w": "#000000",
                "sub_box_bg_w": True,
                "sub_box_color_w": "#000000",
                "sub_box_opacity_w": 0.58,
            },
            "Pop Box Chữ Nhảy Nền Vàng": {
                "enable_sub_w": True,
                "sub_style_w": "Karaoke khung nền từ (Pop Box)",
                "sub_pos_preset_w": "Chính giữa màn hình (50%)",
                "sub_y_ratio_w": 0.50,
                "sub_align_w": "Giữa",
                "sub_words_w": 4,
                "sub_scale_w": 1.05,
                "sub_stroke_width_w": 4,
                "sub_uppercase_w": True,
                "sub_text_color_w": "#FFFFFF",
                "sub_highlight_color_w": "#FFE600",
                "sub_stroke_color_w": "#000000",
                "sub_box_bg_w": True,
                "sub_box_color_w": "#000000",
                "sub_box_opacity_w": 0.55,
            },
        },
        "conversion": {},
        "hook": {
            "Hook Vàng – Đen Cổ Điển": {
                "hook_duration_w": 4.0,
                "hook_y_ratio_w": 0.11,
                "hook_bg_color_w": "#FFD700",
                "hook_fg_color_w": "#111111",
                "hook_border_w": True,
            },
            "Hook Đỏ – Trắng Cảnh Báo": {
                "hook_duration_w": 4.5,
                "hook_y_ratio_w": 0.10,
                "hook_bg_color_w": "#E5232D",
                "hook_fg_color_w": "#FFFFFF",
                "hook_border_w": True,
            },
        },
        "deal_cta": {
            "Deal Đỏ + Giỏ Hàng Hồng Nhún": {
                "deal_position_w": "Góc trên phải",
                "deal_bg_color_w": "#E5232D",
                "deal_fg_color_w": "#FFFFFF",
                "enable_cta_w": True,
                "cta_text_val": "BẤM GIỎ HÀNG GÓC TRÁI!",
                "cta_duration_w": 5.0,
                "cta_color_w": "#FF2D55",
                "cta_y_ratio_w": 0.80,
                "cta_bounce_w": True,
            },
        },
        "watermark_bar": {
            "Thẻ kính @giadinhsudo + Thanh Vàng": {
                "watermark_text_w": "@giadinhsudo",
                "watermark_style_w": "Thẻ kính bo góc (Glass Tag)",
                "watermark_position_w": "Góc trên trái",
                "watermark_opacity_w": 0.75,
                "watermark_scale_w": 1.0,
                "watermark_color_w": "#FFFFFF",
                "progress_bar_w": True,
                "progress_position_w": "Trên cùng",
                "progress_color_w": "#FFE600",
            },
        },
    },
}


def load_presets() -> dict:
    data = deepcopy(DEFAULT_PRESETS_DATA)
    if PRESETS_FILE.exists():
        try:
            saved = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
            if isinstance(saved.get("channels"), dict):
                data["channels"] = saved["channels"]
            if isinstance(saved.get("sections"), dict):
                for sec_key in data["sections"]:
                    if isinstance(saved["sections"].get(sec_key), dict):
                        data["sections"][sec_key] = saved["sections"][sec_key]
            if "active_default_channel" in saved:
                data["active_default_channel"] = str(saved.get("active_default_channel") or "")
        except Exception:
            pass
    return data


def save_presets(data: dict) -> None:
    PRESETS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def save_channel_preset(name: str, payload: dict) -> dict:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Hãy nhập tên cho Hồ sơ Kênh trước khi lưu.")
    data = load_presets()
    data["channels"][clean_name] = payload
    save_presets(data)
    return data


def delete_channel_preset(name: str) -> dict:
    data = load_presets()
    data["channels"].pop(name, None)
    if data.get("active_default_channel") == name:
        data["active_default_channel"] = ""
    save_presets(data)
    return data


def set_default_channel(name: str) -> dict:
    data = load_presets()
    data["active_default_channel"] = name if name in data["channels"] else ""
    save_presets(data)
    return data


def save_section_preset(section: str, name: str, payload: dict) -> dict:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Hãy nhập tên mẫu trước khi lưu.")
    data = load_presets()
    data.setdefault("sections", {}).setdefault(section, {})[clean_name] = payload
    save_presets(data)
    return data


def delete_section_preset(section: str, name: str) -> dict:
    data = load_presets()
    data.setdefault("sections", {}).setdefault(section, {}).pop(name, None)
    save_presets(data)
    return data


def export_presets_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def import_presets_json(raw_text: str, merge: bool = True) -> dict:
    incoming = json.loads(raw_text)
    if not isinstance(incoming, dict):
        raise ValueError("File JSON không đúng định dạng.")
    data = load_presets() if merge else deepcopy(DEFAULT_PRESETS_DATA)
    if not merge:
        data["channels"] = {}
        for k in data["sections"]:
            data["sections"][k] = {}

    if isinstance(incoming.get("channels"), dict):
        data["channels"].update(incoming["channels"])
    if isinstance(incoming.get("sections"), dict):
        for sec_k, sec_v in incoming["sections"].items():
            if isinstance(sec_v, dict):
                data.setdefault("sections", {}).setdefault(sec_k, {}).update(sec_v)
    if incoming.get("active_default_channel"):
        data["active_default_channel"] = str(incoming["active_default_channel"])
    save_presets(data)
    return data