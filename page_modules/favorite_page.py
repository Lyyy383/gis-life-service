"""
page_modules/favorite_page.py — 收藏页（成员二创建，成员五联调接入 favorite_service）

数据源：favorite_service.list(category, enrich=True)
  - 库内只有 poi_id / category / distance / collect_time 快照
  - 名称、地址、电话由 service 调详情接口补全（带进程内缓存）
  - 关掉浏览器重新打开，收藏仍在（SQLite 持久化）

所有进入详情页的入口统一设置 gs_detail_back_page = "favorite"。
"""

import streamlit as st

from services import favorite_service
from utils.config import CATEGORY_OPTIONS
from utils.distance import format_distance


def render():
    st.title("⭐ 我的收藏")

    # ===== 类别筛选栏 =====
    _render_filter()

    st.divider()

    # ===== 收藏列表区 =====
    _render_favorite_list()


# ---------- 内部辅助 ----------

def _render_filter():
    """收藏按类别筛选控件（类别值交给 service，不在页面里过滤）。"""
    cat_options = ["不限"] + CATEGORY_OPTIONS
    current = st.session_state.get("gs_favorite_filter_category")
    default_idx = 0 if current is None else (
        cat_options.index(current) if current in cat_options else 0
    )
    filter_label = st.selectbox(
        "按类别筛选",
        options=cat_options,
        index=default_idx,
    )
    st.session_state.gs_favorite_filter_category = (
        None if filter_label == "不限" else filter_label
    )


def _render_favorite_list():
    """从 service 拉收藏列表并渲染；时间倒序与类别筛选都由 service 负责。"""
    category = st.session_state.get("gs_favorite_filter_category")

    result = favorite_service.list(category, enrich=True)
    if result["code"] != 0:
        st.error("读取收藏失败：%s" % result["msg"])
        return

    items = result["data"]
    st.session_state.gs_favorite_list = items

    if not items:
        _render_empty_state(category)
        return

    st.caption(f"共 {len(items)} 条收藏（按收藏时间倒序）")
    for item in items:
        _render_favorite_card(item)


def _render_empty_state(category):
    """空状态提示：分“该类别下没有”和“完全没有收藏”两种。"""
    if category:
        st.info(f"📭 当前没有「{category}」类别的收藏，切换「不限」看看其他收藏。")
        return

    st.info(
        "📭 还没有收藏任何地点。\n\n"
        "1. 回「首页」输入关键词查询\n"
        "2. 在「结果页」每行点「☆ 收藏」，或在「详情页」点「☆ 收藏此地点」\n"
        "3. 收藏会存进本地数据库，关掉浏览器重新打开仍在"
    )


def _render_favorite_card(item: dict):
    """渲染单条收藏：名称、类别、地址、距离、收藏时间 + 详情/取消。"""
    poi_id = item.get("poi_id") or ""
    name = item.get("name") or "(名称未知)"
    category = item.get("category") or "—"
    address = item.get("address") or "地址暂无"
    distance_str = format_distance(item.get("distance"))
    collect_time = item.get("collect_time") or "时间未知"

    with st.container(border=True):
        col_top, col_badge = st.columns([6, 1])
        with col_top:
            st.markdown(f"**{name}**")
        with col_badge:
            st.caption(f"`{category}`")

        st.caption(f"📌 {address}")
        st.caption(f"📍 {distance_str} · 🕒 收藏于 {collect_time}")

        col_detail, col_remove, _ = st.columns([1, 1, 4])
        with col_detail:
            if st.button("🔍 详情", key=f"fav_detail_{poi_id}"):
                st.session_state.gs_detail_back_page = "favorite"
                st.session_state.gs_selected_poi = item
                st.rerun()

        with col_remove:
            if st.button("🗑️ 取消收藏", key=f"fav_remove_{poi_id}"):
                result = favorite_service.remove(poi_id)
                if result["code"] == 0:
                    st.toast("已取消收藏", icon="✅")
                elif result["code"] == 105:
                    st.toast("该收藏已不存在", icon="ℹ️")
                else:
                    st.warning(result["msg"])
                st.rerun()
