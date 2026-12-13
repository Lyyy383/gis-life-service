"""
page_modules/detail.py — 详情页（成员二创建）

本阶段提供完整的原始需求 8 字段详情展示 + 收藏按钮两态 + 明确的返回来源。

原始需求 8 字段（来源：需求分析报告 表 1-1 + 表 1-2 + 功能清单表 3-1）：
  1. 名称        2. 类别        3. 完整地址    4. 联系电话
  5. 评分 (0-5)  6. 经纬度      7. 营业时间    8. 今日营业时间

距离不属于 8 字段，放在表格外作为辅助信息。"在高德地图打开"是操作按钮，
也不算字段。

数据源：gs_selected_poi（结果页/收藏页跳转时写入完整 PoiDict）。
返回来源：gs_detail_back_page（进入详情前由 results/favorite_page 设置）。
收藏：按钮两态与增删走 favorite_service，落 SQLite。
"""

import streamlit as st

from services import favorite_service


# 原始需求规定的 8 个详情字段（不得增删改）
# 顺序：核心标识 → 联系方式 → 评分 → 位置 → 营业时间
# optional=True 的字段在 None/空时显示"暂无"
_DETAIL_FIELDS = [
    ("名称",          "name",           False),   # 必填，必须有
    ("类别",          "category",       False),   # 必填
    ("完整地址",      "address",        True),
    ("联系电话",      "tel",            True),
    ("评分 (0-5)",    "rating",         True),
    ("经纬度",        "location",       True),
    ("营业时间",      "business_hours", True),
    ("今日营业时间",  "today_hours",    True),
]


def render():
    st.title("🔍 地点详情")

    # 前置条件检查
    if st.session_state.gs_selected_poi is None:
        st.warning(
            "⚠️ 尚未选择地点。请先在「结果页」点击某个地点的"
            "「查看详情」，或在「收藏页」点击某个收藏条目。"
        )
        return

    poi = st.session_state.gs_selected_poi or {}

    # ===== 标题区 =====
    _render_detail_header(poi)

    # ===== 8 字段详情表 =====
    st.divider()
    _render_8_fields(poi)

    # ===== 辅助信息（不在 8 字段内） =====
    distance_str = _format_distance_line(poi.get("distance"))
    if distance_str:
        st.caption(distance_str)

    st.divider()

    # ===== 底部操作栏 =====
    col1, col2, col3 = st.columns([2, 2, 1])

    with col1:
        _render_favorite_button(poi)

    with col2:
        _render_amap_link_button(poi)

    with col3:
        if st.button("← 返回", use_container_width=True):
            # 读取明确的来源页面状态（由 results/favorite_page 进入详情时设置）
            back_page = st.session_state.gs_detail_back_page
            # 安全回退：来源状态缺失或值不合法 → 首页
            valid_backs = {"results", "favorite"}
            st.session_state.gs_current_page = (
                back_page if back_page in valid_backs else "home"
            )
            st.session_state.gs_selected_poi = None
            st.rerun()


# ---------- 内部辅助 ----------

def _render_detail_header(poi: dict):
    """标题区：POI 名称 + 类别标签。"""
    name = poi.get("name") or "(名称未知)"
    category = poi.get("category") or "(类别未知)"
    st.header(name)
    st.caption(f"🏷️ {category}")


def _render_8_fields(poi: dict):
    """
    渲染原始需求规定的 8 个字段。

    处理规则：
      - optional=True + None/空 → "暂无"
      - rating 非 None → "x.x / 5.0"（避免空评分被误显示为 0 分）
      - tel 多值分号分隔 → " / " 连接
      - location "经度,纬度" → 拆分为 "经度 x.xx，纬度 y.yy"
      - 其他 → str()
    """
    with st.container(border=True):
        for label, key, optional in _DETAIL_FIELDS:
            value = poi.get(key)

            # 1. 可选 + None/空 → "暂无"
            if optional and (value is None or value == ""):
                display = "暂无"

            # 2. 评分 → "x.x / 5.0"（None 已在 optional 分支处理）
            elif key == "rating" and value is not None:
                display = f"{value} / 5.0"

            # 3. 经纬度拆分
            elif key == "location" and value:
                parts = str(value).split(",")
                if len(parts) == 2:
                    display = f"经度 {parts[0].strip()}，纬度 {parts[1].strip()}"
                else:
                    display = str(value)

            # 4. 电话多值分号 → 换行分隔（不编造号码）
            elif key == "tel" and value and ";" in str(value):
                phones = [p.strip() for p in str(value).split(";") if p.strip()]
                display = " / ".join(phones)

            # 5. 其他 → str()
            elif value is not None:
                display = str(value)
            else:
                display = "暂无"

            st.markdown(f"**{label}**：{display}")


def _format_distance_line(distance) -> str | None:
    """距离格式化（辅助信息，不在 8 字段内）。"""
    if distance is None:
        return None
    try:
        d = int(distance)
    except (TypeError, ValueError):
        return None
    if d < 1000:
        return f"📍 距参考点约 {d} 米"
    return f"📍 距参考点约 {d / 1000:.1f} 千米"


def _render_favorite_button(poi: dict):
    """
    收藏 / 取消收藏按钮（真实持久化，落 SQLite）。

    需求：点「收藏」入库，再点一次为取消；同一地点不会存两条。
      - 按钮两态由 favorite_service.is_favorite() 决定
      - 收藏成功 / 已在收藏中 / 已取消 / 已不存在 各有提示，不吞异常
    """
    poi_id = poi.get("poi_id") or ""

    if not poi_id:
        st.info("（无 POI ID，无法收藏）")
        return

    if favorite_service.is_favorite(poi_id):
        if st.button("⭐ 已收藏（点击取消）", type="secondary", use_container_width=True):
            result = favorite_service.remove(poi_id)
            if result["code"] == 0:
                st.toast("已取消收藏", icon="✅")
            elif result["code"] == 105:
                st.toast("该收藏已不存在", icon="ℹ️")
            else:
                st.warning(result["msg"])
            st.rerun()
    else:
        if st.button("☆ 收藏此地点", type="primary", use_container_width=True):
            result = favorite_service.add(poi)
            if result["code"] == 0:
                st.toast("已收藏，可在「收藏页」查看", icon="✅")
            elif result["code"] == 104:
                st.toast("该地点已在收藏中", icon="ℹ️")
            else:
                st.warning(result["msg"])
            st.rerun()


def _render_amap_link_button(poi: dict):
    """「在高德地图打开」操作按钮。空时显示合理的不可用提示，不生成虚假链接。"""
    amap_url = poi.get("amap_url")

    if amap_url:
        st.link_button(
            "🗺️ 在高德地图打开",
            url=amap_url,
            use_container_width=True,
        )
    else:
        st.info("（无可用的高德地图跳转链接）")
