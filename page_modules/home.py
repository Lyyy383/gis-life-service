"""
page_modules/home.py — 首页（成员二创建）

职责：
  用户输入关键词、选择查询半径、选择生活服务类别，
  通过 st.form 一次提交，将查询条件保存到 session_state，
  供后续结果页接入使用。

⚠️ 本阶段只实现前端表单交互：
  - 不发送 HTTP 请求
  - 不调用任何 service
  - 不展示虚构的查询结果
  - 不做 typecode 映射（由成员四 amap_client.py 负责）
"""

import streamlit as st

from services import search_service
from services.common import CODE_EMPTY_INPUT, CODE_INVALID_ARG, CODE_NO_RESULT
from utils.config import (
    CATEGORY_OPTIONS,
    DEFAULT_LOCATION,
    DEFAULT_RADIUS_INDEX,
    RADIUS_LABELS,
    RADIUS_OPTIONS_METERS,
)


def render():
    """首页渲染入口，由 app.py 调用。"""

    # ===== 页面标题 =====
    st.title("生活服务查询与推荐")
    st.caption(
        "输入关键词、选择查询半径和生活服务类别，"
        "查询学校与社区周边 5 km 以内的生活服务设施。"
    )

    st.divider()

    # ===== 主查询表单 =====
    # 使用 st.form 将所有查询条件统一提交，避免每改一个参数就触发一次请求。
    with st.form("query_form", clear_on_submit=False):

        col1, col2, col3 = st.columns([3, 2, 2])

        with col1:
            keyword = st.text_input(
                "关键词",
                placeholder="如：咖啡、餐饮、医院、银行...",
                value=st.session_state.get("gs_query_keyword", ""),
                help="支持直接输入生活服务关键词，留空则仅按类别筛选",
            )

        with col2:
            radius_index = st.selectbox(
                "查询半径",
                options=range(len(RADIUS_LABELS)),
                format_func=lambda i: RADIUS_LABELS[i],
                index=st.session_state.get("gs_query_radius_index", DEFAULT_RADIUS_INDEX),
                help="仅支持四档固定半径，不提供自定义输入",
            )

        with col3:
            category_options = ["不限"] + CATEGORY_OPTIONS
            current_cat = st.session_state.get("gs_query_category")
            category_index = 0 if current_cat is None else (
                category_options.index(current_cat)
                if current_cat in category_options
                else 0
            )
            category_label = st.selectbox(
                "生活服务类别",
                options=category_options,
                index=category_index,
                help='六大生活服务类别，可留「不限」同时使用关键词',
            )

        # 提交按钮（st.form_submit_button 点击后整表单内容才会被读取）
        submitted = st.form_submit_button(
            "🔍 查询",
            type="primary",
            use_container_width=True,
        )

    # ===== 表单提交后的处理 =====
    if submitted:
        # 用当前表单值（而不是 session_state 旧值）做空输入校验
        if not keyword.strip() and category_label == "不限":
            st.warning("⚠️ 请至少输入一个关键词，或选择一个生活服务类别。")
        else:
            _handle_submission(
                keyword=keyword.strip(),
                radius_index=radius_index,
                category_label=category_label,
            )

    # ===== 空输入校验（未提交但条件无效时也给提示） =====
    # 检查的是 session_state 中上次提交的状态，不是当前表单值
    if not st.session_state.gs_query_submitted:
        st.info("💡 提示：请至少输入一个关键词，或选择一个生活服务类别。")

    # ===== 显示当前 session_state 状态（调试可见，方便检查） =====
    _show_current_state()


# ---------- 内部辅助 ----------

def _handle_submission(keyword: str, radius_index: int, category_label: str):
    """
    保存查询条件并调用 search_service 发起一次真实查询。

    st.form 一次提交只发一次请求，避免改一个参数就打一次接口。
    三类异常（空输入 / 接口失败 / 无结果）在这里各用各的提示，文案互不混用。

    :param keyword:   清洗后的关键词（已 strip）
    :param radius_index: 0-3 的半径选项索引
    :param category_label: 类别下拉框选中值（"不限" 或 6 类之一）
    """
    category = None if category_label == "不限" else category_label
    radius = RADIUS_OPTIONS_METERS[radius_index]

    # 先落查询条件，结果页/详情页都从这里读
    st.session_state.gs_query_keyword = keyword
    st.session_state.gs_query_radius_index = radius_index
    st.session_state.gs_query_category = category
    st.session_state.gs_query_submitted = True

    # 新查询开始 → 清除旧的结果、推荐、选中 POI
    # （不清除 gs_favorite_list，因为收藏是独立功能，不依赖本次查询）
    st.session_state.gs_selected_poi = None
    st.session_state.gs_search_results = None
    st.session_state.gs_recommendations = None

    with st.spinner("正在查询周边地点…"):
        result = search_service.search(DEFAULT_LOCATION, keyword, category, radius, 20)

    if result["code"] == 0:
        st.session_state.gs_search_results = result["data"]
        st.success(
            "✅ 共找到 %s 个地点，请切换到「结果页」查看。" % len(result["data"])
        )
    elif result["code"] == CODE_NO_RESULT:
        # 无结果：查到了，但这个范围没有符合条件的地点（不是接口故障）
        st.session_state.gs_search_results = []
        st.info("🔍 该范围内没有找到符合条件的地点，试试更换关键词或放大查询半径。")
    elif result["code"] == CODE_EMPTY_INPUT:
        st.warning("⚠️ 请输入关键词或选择一个生活服务类别后再查询。")
    elif result["code"] == CODE_INVALID_ARG:
        st.warning("⚠️ 查询条件不合法：%s" % result["msg"])
    else:
        # 接口失败：超时/网络/Key/高德报错，统一在服务层收口成 102
        st.error("❌ 查询失败：接口暂时不可用，请稍后重试。")
        st.caption("技术信息：%s" % result["msg"])


def _show_current_state():
    """
    查询条件回顾 expander。

    用户交互价值：让提交过查询的用户能回顾自己填了什么条件。
    默认折叠，不影响正常浏览。
    """
    with st.expander("📋 本次查询条件回顾", expanded=False):
        if st.session_state.gs_query_submitted:
            st.markdown(
                f"""
                - **关键词**：{st.session_state.gs_query_keyword or "(未填)"}
                - **查询半径**：{RADIUS_LABELS[st.session_state.gs_query_radius_index]}
                - **生活服务类别**：{st.session_state.gs_query_category or "不限"}
                """
            )
        else:
            st.caption("（尚未提交查询条件）")
