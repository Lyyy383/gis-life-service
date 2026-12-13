"""
app.py — Streamlit 主入口（成员二创建）

职责：
  1. st.set_page_config（全局一次，必须在任何其他 streamlit 调用前）
  2. session_state 全局初始化（每次运行 app 时执行一次）
  3. st.navigation() + st.Page() 完全控制侧边栏导航（官方推荐方式）
  4. 四个子页面的 render() 函数作为 entry_point

⚠️ 本文件不调用任何 service、不访问数据库、不请求高德 API。
⚠️ 根目录 page_modules/ 存放子页面，避免触发 Streamlit 自动 pages 路由。
   原设计文档 module_design.md 中 pages/ 目录名与 Streamlit 自动路由冲突，
   这里改为 page_modules/，import 路径保持清晰。
"""

import streamlit as st

from utils.config import DEFAULT_RADIUS_INDEX
from page_modules import home as home_page
from page_modules import results as results_page
from page_modules import detail as detail_page
from page_modules import favorite_page as favorite_page


# ============ 1. 全局页面配置（必须是第一个 streamlit 调用） ============
st.set_page_config(
    page_title="生活服务查询与推荐系统",
    page_icon="📍",
    layout="centered",
    initial_sidebar_state="expanded",
)


# ============ 2. session_state 全局初始化 ============
# 统一前缀 gs_（GIS Service），避免与其他变量冲突
# st.navigation() 切换页面不会重置 session_state，这里只在首次进入时初始化
def _ensure_session_state():
    """初始化所有页面共享的全局 session_state 变量。"""

    # 最近一次提交的查询条件（首页设置、结果页/详情页/收藏页读取）
    if "gs_query_keyword" not in st.session_state:
        st.session_state.gs_query_keyword = ""
    if "gs_query_radius_index" not in st.session_state:
        st.session_state.gs_query_radius_index = DEFAULT_RADIUS_INDEX
    if "gs_query_category" not in st.session_state:
        st.session_state.gs_query_category = None       # None = "不限"
    if "gs_query_submitted" not in st.session_state:
        st.session_state.gs_query_submitted = False

    # 当前选中的 POI（供详情页使用，后续从结果页跳转时设置）
    if "gs_selected_poi" not in st.session_state:
        st.session_state.gs_selected_poi = None

    # 最近一次查询结果（本阶段无真实 service 返回，留空；联调后由 search_service 填充）
    if "gs_search_results" not in st.session_state:
        st.session_state.gs_search_results = None

    # 最近一次推荐结果（后续 recommend_service 返回，联调前留空）
    if "gs_recommendations" not in st.session_state:
        st.session_state.gs_recommendations = None

    # 当前收藏列表（后续 favorite_service 返回，联调前留空）
    if "gs_favorite_list" not in st.session_state:
        st.session_state.gs_favorite_list = None

    # 收藏页类别筛选（后续 favorite_page.py 使用，默认不限）
    if "gs_favorite_filter_category" not in st.session_state:
        st.session_state.gs_favorite_filter_category = None

    # 详情页来源（results / favorite）——进入详情前设置，返回按钮读取
    if "gs_detail_back_page" not in st.session_state:
        st.session_state.gs_detail_back_page = None  # None → 安全回退首页


_ensure_session_state()


# ============ 3. 页面定义（st.Page + st.navigation） ============
# st.Page() 的 entry_point 参数是一个可调用对象（函数），
# Streamlit 调用时会执行该函数，其内容会被渲染到当前页面。
# 这种方式可以：
#   1. 完全手动控制侧边栏（中文标题、emoji、顺序）
#   2. 避免根目录 pages/ 触发自动路由造成双重导航
#   3. session_state 全局共享

home_entry = st.Page(
    home_page.render,
    title="首页",
    icon="🏠",
    url_path="home",
    default=True,          # 首次进入时默认加载首页
)
results_entry = st.Page(
    results_page.render,
    title="结果页",
    icon="📋",
    url_path="results",
)
detail_entry = st.Page(
    detail_page.render,
    title="详情页",
    icon="🔍",
    url_path="detail",
)
favorite_entry = st.Page(
    favorite_page.render,
    title="收藏页",
    icon="⭐",
    url_path="favorite",
)

# st.navigation() 返回 Navigation 实例，pg.run() 处理侧边栏渲染和页面切换
pg = st.navigation([home_entry, results_entry, detail_entry, favorite_entry])

pg.run()
