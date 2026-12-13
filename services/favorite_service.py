# -*- coding: utf-8 -*-
"""
favorite_service.py —— 收藏服务（成员五）

职责：
  1. 收藏、取消收藏、查询收藏列表、判断是否已收藏、聚合收藏偏好类别；
  2. 通过成员三 data.db 的 favorite 表读写，不自己写 SQL、不 import sqlite3；
  3. SQLite 异常统一收口为 103，不向上抛原始错误；
  4. 列表默认只返回库里真实存在的 5 个字段，需要名称/地址时按需补全（enrich）。

口径：
  - 无登录体系，单机单用户固定 session_id="default"，保证关掉重开数据还在；
  - 同一地点不会存两条：由 favorite 表 (session_id, poi_id) 联合主键拦截；
  - POI 全量字段不入库，库内只有类别与距离快照。

依赖：只依赖 data.db（成员三）与 data.amap_client（成员四）。
"""

from data import amap_client, db
from services.common import (
    CATEGORY_WITH_OTHER,
    CODE_ALREADY_FAVORITED,
    CODE_DB_FAIL,
    CODE_INVALID_ARG,
    CODE_NOT_FAVORITED,
    POI_FIELDS,
    err,
    ok,
)

DEFAULT_SESSION_ID = "default"     # 单用户场景固定会话
DEFAULT_CATEGORY = "其他"          # 类别缺失时的落库值，与 amap_client 口径一致

# 补全用的 POI 详情缓存：Streamlit 每次交互都会重跑页面，
# 没有缓存就会对同一批收藏反复发请求，容易把接口配额打光。
_detail_cache = {}


def _ok(data, msg="success"):
    return ok(data, msg)


def _err(code, msg):
    return err(code, msg)


def _prepare_db():
    """
    确保 favorite 表存在（IF NOT EXISTS，可重复执行）。

    每次操作前调用一次：连接是短连接，成本可忽略；
    这样即使测试或部署中途换了库文件，也不会出现“建表在 A 库、读写在 B 库”。
    """
    db.init_db()


def _safe_distance(distance):
    """距离只接受非负整数，其他一律记 None（不填 0、不猜测）。"""
    if isinstance(distance, bool):
        return None
    if isinstance(distance, int):
        return distance if distance >= 0 else None
    if isinstance(distance, float):
        return int(distance) if distance >= 0 else None
    return None


def _fetch_detail(poi_id):
    """补全单条 POI 详情；失败返回 None（该条降级为“暂无”，不拖垮整个列表）。"""
    try:
        result = amap_client.get_place_detail(poi_id)
    except Exception:
        return None

    if isinstance(result, dict) and result.get("code") == 0 \
            and isinstance(result.get("data"), dict):
        return result["data"]
    return None


def _build_item(row):
    """把库里的一行转成 PoiDict 结构，未知字段先留 None。"""
    item = {field: None for field in POI_FIELDS}
    item["poi_id"] = row.get("poi_id")
    item["category"] = row.get("category")
    item["distance"] = row.get("distance")
    item["collect_time"] = row.get("collect_time")
    return item


def _enrich(item):
    """用详情接口补全名称/地址/电话等展示字段，库内快照优先不被覆盖。"""
    poi_id = item.get("poi_id")
    if not poi_id:
        return item

    detail = _detail_cache.get(poi_id)
    if detail is None:
        detail = _fetch_detail(poi_id)
        if detail is None:
            return item          # 单条补全失败：保持 None，页面显示“暂无”
        _detail_cache[poi_id] = detail

    for field in POI_FIELDS:
        if item.get(field) is None and detail.get(field) is not None:
            item[field] = detail[field]
    return item


def _check_session(session_id):
    return isinstance(session_id, str) and session_id != ""


def add(poi, session_id=DEFAULT_SESSION_ID):
    """
    收藏一个地点。

    参数：
      poi        : 完整或部分 PoiDict（至少要有 poi_id）
      session_id : 会话标识，默认 "default"
    返回：
      code=0   收藏成功
      code=104 该地点已在收藏中（被联合主键拦截，不重复入库）
      code=101 参数不合法（缺 poi_id / 会话为空）
      code=103 数据库异常
    """
    if not _check_session(session_id):
        return _err(CODE_INVALID_ARG, "会话标识不能为空")

    if not isinstance(poi, dict):
        return _err(CODE_INVALID_ARG, "收藏内容格式错误")

    poi_id = poi.get("poi_id")
    if not isinstance(poi_id, str) or poi_id.strip() == "":
        return _err(CODE_INVALID_ARG, "缺少 poi_id，无法收藏")

    category = poi.get("category") or DEFAULT_CATEGORY
    if category not in CATEGORY_WITH_OTHER:
        return _err(CODE_INVALID_ARG, "不支持的业务类别：%s" % category)

    distance = _safe_distance(poi.get("distance"))

    try:
        _prepare_db()
        inserted = db.add_favorite(session_id, poi_id, category, distance)
    except Exception as exc:
        return _err(CODE_DB_FAIL, "收藏失败：%s" % exc)

    if not inserted:
        return _err(CODE_ALREADY_FAVORITED, "该地点已在收藏中")

    return _ok(None, "收藏成功")


def remove(poi_id, session_id=DEFAULT_SESSION_ID):
    """
    取消收藏（按 poi_id 精确匹配，不按名称删）。

    返回：
      code=0   已取消
      code=105 该收藏不存在（幂等，不报错）
      code=101 poi_id 为空 / 会话为空
      code=103 数据库异常
    """
    if not _check_session(session_id):
        return _err(CODE_INVALID_ARG, "会话标识不能为空")

    if not isinstance(poi_id, str) or poi_id.strip() == "":
        return _err(CODE_INVALID_ARG, "缺少 poi_id，无法取消收藏")

    try:
        _prepare_db()
        deleted = db.remove_favorite(session_id, poi_id)
    except Exception as exc:
        return _err(CODE_DB_FAIL, "取消收藏失败：%s" % exc)

    if deleted == 0:
        return _err(CODE_NOT_FAVORITED, "该收藏不存在或已被取消")

    return _ok(None, "已取消收藏")


def list(category=None, session_id=DEFAULT_SESSION_ID, enrich=False):
    """
    查询收藏列表（时间倒序）。

    参数：
      category   : 6 类之一 / “其他”，或 None / "" / “不限”（全部）
      session_id : 会话标识，默认 "default"
      enrich     : True 时用详情接口补全名称、地址等展示字段（单条失败降级为“暂无”）
    返回：
      {"code", "msg", "data": [PoiDict + collect_time]}
      空收藏返回 code=0 + []（页面据空列表显示空状态）
    """
    if not _check_session(session_id):
        return _err(CODE_INVALID_ARG, "会话标识不能为空")

    if category in (None, "", "不限", "全部"):
        category = None
    elif category not in CATEGORY_WITH_OTHER:
        return _err(CODE_INVALID_ARG, "不支持的业务类别：%s" % category)

    try:
        _prepare_db()
        rows = db.list_favorites(session_id, category)
    except Exception as exc:
        return _err(CODE_DB_FAIL, "读取收藏失败：%s" % exc)

    items = [_build_item(row) for row in rows]
    if enrich:
        items = [_enrich(item) for item in items]
    return _ok(items)


def is_favorite(poi_id, session_id=DEFAULT_SESSION_ID):
    """
    是否已收藏（详情页按钮两态用）。

    返回 bool。查询失败时返回 False，让按钮保持“未收藏”，
    真正写入时由 add() 返回 103 暴露数据库问题，不在此处吞掉写失败。
    """
    if not _check_session(session_id):
        return False
    if not isinstance(poi_id, str) or poi_id.strip() == "":
        return False

    try:
        _prepare_db()
        return bool(db.is_favorited(session_id, poi_id))
    except Exception:
        return False


def get_favorite_categories(session_id=DEFAULT_SESSION_ID):
    """
    收藏中出现过的类别（去重、按名称排序），供 recommend_service 计算类别偏好。

    无收藏或查询失败时返回 []。
    """
    if not _check_session(session_id):
        return []

    try:
        _prepare_db()
        return db.get_categories(session_id)
    except Exception:
        return []
