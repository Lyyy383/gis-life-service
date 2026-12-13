"""
page_modules/results.py — 结果页（成员二创建，成员五联调接入服务）

数据链路：gs_search_results → filter_service → rank_service → 列表；
         排好序的完整列表再交给 recommend_service 出 Top-5。
临时收藏已替换为 favorite_service（SQLite 持久化，重启后仍在）。
所有进入详情页的入口都设置 gs_detail_back_page = "results"。
"""

import streamlit as st

from services import favorite_service, filter_service, rank_service, recommend_service
from utils.config import CATEGORY_OPTIONS, RADIUS_LABELS, RADIUS_OPTIONS_METERS


def render():
    st.title("📋 查询结果")

    # 前置条件检查
    if not st.session_state.gs_query_submitted:
        st.warning(
            "⚠️ 尚未提交查询条件。请先在「首页」输入关键词或选择类别，"
            "点击「🔍 查询」后再来查看结果。"
        )
        return

    # ===== 条件回顾条 =====
    _render_query_summary()
    st.divider()

    # ===== 筛选栏 =====
    _render_filter_bar()
    st.divider()

    # ===== 依次过 filter → rank，只算一次，列表与推荐共用 =====
    ranked = _prepare_ranked_pois()
    shown = _apply_limit(ranked)
    recommendations = _prepare_recommendations(ranked)

    # ===== POI 结果区 =====
    with st.container(border=True):
        st.subheader("📍 搜索结果")
        _render_poi_list(shown, ranked)

    st.divider()

    # ===== 推荐区 =====
    with st.container(border=True):
        st.subheader("⭐ 智能推荐 Top-5")
        st.caption("（按 0.5×距离 + 0.3×类别 + 0.2×评分 加权排序）")
        _render_recommendations(recommendations)


# ---------- 内部辅助 ----------

def _render_query_summary():
    """展示当前查询条件的摘要。"""
    kw = st.session_state.gs_query_keyword or "(未填)"
    cat = st.session_state.gs_query_category or "不限"
    radius = RADIUS_LABELS[st.session_state.gs_query_radius_index]
    st.caption(f"查询条件：关键词「{kw}」 · 类别「{cat}」 · 半径「{radius}」")


def _render_filter_bar():
    """筛选 / 排序 / 条数切换栏：只改 state，真正的处理交给 service。"""
    col1, col2, col3 = st.columns(3)

    with col1:
        count_limit = st.radio(
            "返回条数",
            options=[10, 20],
            horizontal=True,
            help="需求规定固定两档",
        )
        st.session_state.gs_result_limit = count_limit

    with col2:
        st.radio(
            "排序方式",
            options=["距离升序"],
            horizontal=True,
            disabled=True,
            help="由 rank_service 保证",
        )

    with col3:
        cat_options = ["不限"] + CATEGORY_OPTIONS
        default = st.session_state.gs_query_category or "不限"
        secondary_cat = st.selectbox(
            "类别筛选",
            options=cat_options,
            index=cat_options.index(default) if default in cat_options else 0,
            help="search 返回后二次按类别筛选",
        )
        st.session_state.gs_result_filter_category = (
            None if secondary_cat == "不限" else secondary_cat
        )


# ---------- 服务调用 ----------

def _prepare_ranked_pois():
    """
    对原始查询结果依次执行 filter_service → rank_service。

    返回排好序的完整列表（不受条数影响，推荐也要用它）；无结果时返回 None。
    """
    raw = st.session_state.gs_search_results
    if raw is None:
        return None

    filtered = filter_service.filter_by_category(
        raw, st.session_state.gs_result_filter_category
    )
    if filtered["code"] != 0:
        st.warning("筛选失败：%s" % filtered["msg"])
        return []

    ranked = rank_service.sort_by_distance(filtered["data"])
    if ranked["code"] != 0:
        st.warning("排序失败：%s" % ranked["msg"])
        return filtered["data"]

    return ranked["data"]


def _apply_limit(ranked):
    """按页面选中的 10 / 20 截断，只影响列表展示，不影响推荐。"""
    if ranked is None:
        return None

    limited = rank_service.apply_limit(ranked, st.session_state.gs_result_limit)
    if limited["code"] != 0:
        st.warning("条数设置失败：%s" % limited["msg"])
        return ranked
    return limited["data"]


def _prepare_recommendations(ranked):
    """
    用收藏偏好算 Top-5 推荐；得分来源与理由由 recommend_service 生成。

    收藏偏好取不到（如数据库异常）时按无偏好计算，不阻塞页面。
    """
    if ranked is None:
        return None

    radius = RADIUS_OPTIONS_METERS[st.session_state.gs_query_radius_index]
    preferred = favorite_service.get_favorite_categories()

    result = recommend_service.get_recommendations(ranked, radius, preferred)
    if result["code"] != 0:
        # 6 = 没有候选（例如筛选后为空），不是错误，按暂无推荐展示
        return []

    st.session_state.gs_recommendations = result["data"]
    return result["data"]


# ---------- POI 列表渲染 ----------

def _render_poi_list(pois, ranked):
    """
    渲染 POI 列表。

    :param pois:   截断后要展示的列表（None 表示还没查询）
    :param ranked: 筛排后的完整列表，用于显示命中条数
    """
    if pois is None:
        st.info(
            "📭 还没有查询结果。\n\n"
            "请先在「首页」输入关键词或选择类别，点击「🔍 查询」后再来查看。"
        )
        return

    if len(pois) == 0:
        if st.session_state.gs_result_filter_category:
            st.info("🔍 当前类别下没有符合条件的地点，试试切换「不限」。")
        else:
            st.info("🔍 未找到符合条件的地点。")
        return

    st.caption(f"共找到 {len(ranked)} 个地点，展示前 {len(pois)} 个")

    for idx, poi in enumerate(pois):
        _render_poi_card(idx + 1, poi)


def _render_poi_card(rank: int, poi: dict):
    """
    渲染单个 POI 卡片。

    卡片布局：
      ① 排名 + 名称 + 类别 badge
      ② 距离 + 评分
      ③ 地址
      ④ 收藏快速入口 + 查看详情按钮

    所有进入详情页的入口统一设置 gs_detail_back_page = "results"。
    """
    from utils.distance import format_distance

    poi_id = poi.get("poi_id") or ""
    name = poi.get("name") or "(名称未知)"
    category = poi.get("category") or "—"
    distance_str = format_distance(poi.get("distance"))
    address = poi.get("address") or "地址未知"
    rating = poi.get("rating")

    # 当前是否已收藏（读数据库，不是前端临时状态）
    is_fav = favorite_service.is_favorite(poi_id) if poi_id else False

    with st.container(border=True):
        # 第一行：排名 + 名称 + 类别
        col_top, col_badge = st.columns([6, 1])
        with col_top:
            st.markdown(f"**{rank}. {name}**")
        with col_badge:
            st.caption(f"`{category}`")

        # 第二行：距离 + 评分
        col_dist, col_rating, _ = st.columns([1, 1, 4])
        with col_dist:
            st.caption(f"📍 {distance_str}")
        with col_rating:
            if rating is not None:
                st.caption(f"⭐ {rating}")
            else:
                st.caption("⭐ 暂无评分")

        # 第三行：地址
        st.caption(f"📌 {address}")

        # 第四行：收藏快速入口 + 查看详情按钮
        col_fav, col_detail = st.columns([1, 1])
        with col_fav:
            if poi_id:
                if is_fav:
                    if st.button("⭐ 已收藏", key=f"quick_fav_on_{poi_id}"):
                        _remove_favorite(poi_id)
                else:
                    if st.button("☆ 收藏", key=f"quick_fav_off_{poi_id}"):
                        _add_favorite(poi)
        with col_detail:
            if st.button("🔍 查看详情", key=f"poi_detail_{poi_id or rank}"):
                # 明确设置来源为 results（让详情页返回时回到这里）
                st.session_state.gs_detail_back_page = "results"
                st.session_state.gs_selected_poi = poi
                st.rerun()


def _add_favorite(poi):
    """收藏一条 POI，按服务返回码给不同提示（104 = 已在收藏中）。"""
    result = favorite_service.add(poi)
    if result["code"] == 0:
        st.toast("已加入收藏", icon="✅")
    elif result["code"] == 104:
        st.toast("该地点已在收藏中", icon="ℹ️")
    else:
        st.warning(result["msg"])
    st.rerun()


def _remove_favorite(poi_id):
    """取消收藏（105 = 本来就不存在，按幂等处理）。"""
    result = favorite_service.remove(poi_id)
    if result["code"] == 105:
        st.toast("该收藏已不存在", icon="ℹ️")
    elif result["code"] != 0:
        st.warning(result["msg"])
    else:
        st.toast("已取消收藏", icon="✅")
    st.rerun()


# ---------- Top-5 推荐渲染 ----------

def _render_recommendations(recs):
    """
    渲染 Top-5 推荐卡片列表。

    :param recs: None=还没查询；[]=无可推荐；list=recommend_service 的 data
                 每项结构：{"poi", "recommend_score", "recommend_reason", "score_detail"}
    """
    if recs is None:
        st.info("📭 还没有查询结果，提交查询后这里会给出 Top-5 推荐。")
        return

    if len(recs) == 0:
        st.info("暂无推荐地点，试试更换关键词或放宽筛选条件。")
        return

    for idx, rec in enumerate(recs):
        _render_recommend_card(idx + 1, rec)


def _render_recommend_card(rank: int, rec: dict):
    """
    渲染单个推荐卡片。

    所有进入详情页的入口统一设置 gs_detail_back_page = "results"。
    """
    from utils.distance import format_distance

    poi = rec.get("poi") or {}
    score = rec.get("recommend_score")
    reason = rec.get("recommend_reason") or "综合推荐"

    poi_id = poi.get("poi_id") or ""
    name = poi.get("name") or "(名称未知)"
    distance_str = format_distance(poi.get("distance"))

    with st.container(border=True):
        col_title, col_score = st.columns([5, 2])
        with col_title:
            st.markdown(f"**🥇 Top-{rank}  {name}**")
            st.caption(f"📍 {distance_str} — {reason}")
        with col_score:
            if score is not None:
                score_str = f"{score * 100:.0f}分"
                st.metric("推荐分", score_str, label_visibility="collapsed")
            else:
                st.caption("—")

        if st.button("🔍 查看详情", key=f"rec_detail_{poi_id or rank}"):
            st.session_state.gs_detail_back_page = "results"
            st.session_state.gs_selected_poi = poi
            st.rerun()
