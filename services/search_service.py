# -*- coding: utf-8 -*-
"""
search_service.py —— 查询服务（成员五）

职责：
  1. 校验页面传入的查询条件（关键词 / 类别 / 半径 / 条数 / 参考点）；
  2. 调用成员四 amap_client 完成周边检索与详情查询；
  3. 把接口返回结果标准化为 13 字段 PoiDict；
  4. 把下游错误统一收口成 {code, msg, data}，不向上抛原始异常，也不吞掉。

依赖：只依赖 data.amap_client，不直接发 HTTP、不写 SQL。
"""

from data import amap_client
from services.common import (
    CATEGORY_OPTIONS,
    CODE_API_FAIL,
    CODE_EMPTY_INPUT,
    CODE_INVALID_ARG,
    CODE_NO_RESULT,
    CODE_OK,
    LIMIT_MAX,
    LIMIT_MIN,
    POI_FIELDS,
    RADIUS_OPTIONS,
    err,
    ok,
)

# amap_client 中属于“参数问题”的错误码：
# 2 location 非法、3 半径非法、4 条数非法、10 类别非法、11 poi_id 为空
_AMAP_ARG_ERROR_CODES = (2, 3, 4, 10, 11)


def _ok(data, msg="success"):
    return ok(data, msg)


def _err(code, msg):
    return err(code, msg)


def _normalize_poi(raw):
    """把 amap_client 的 item 标准化为 13 字段 PoiDict，缺失补 None。"""
    if not isinstance(raw, dict):
        return None
    return {field: raw.get(field) for field in POI_FIELDS}


def _normalize_list(items):
    """批量标准化，丢弃非字典项；空输入返回 []，不返回 None。"""
    if not items:
        return []
    normalized = []
    for item in items:
        poi = _normalize_poi(item)
        if poi is not None:
            normalized.append(poi)
    return normalized


def _fail_from_amap(result):
    """把 amap_client 的错误结构翻译成服务层错误码。"""
    raw_code = result.get("code")
    msg = result.get("msg") or "查询失败"

    if raw_code == CODE_NO_RESULT:
        return _err(CODE_NO_RESULT, msg)
    if raw_code in _AMAP_ARG_ERROR_CODES:
        return _err(CODE_INVALID_ARG, msg)
    # 1 未配置 Key、5 高德报错、7 超时、8 网络失败、9 其他 → 统一为接口失败
    return _err(CODE_API_FAIL, msg)


def search(location, keyword="", category=None, radius=1000, limit=20):
    """
    周边检索（主入口）。

    参数：
      location : "经度,纬度"
      keyword  : 关键词，可为空（此时必须给 category）
      category : 6 类之一，或 None（不限）
      radius   : 500 / 1000 / 3000 / 5000（米）
      limit    : 1~20，页面只用 10 / 20
    返回：
      {"code", "msg", "data": list[PoiDict]}，data 已按距离升序（由 amap_client 保证）
    """
    keyword = (keyword or "").strip()

    if not keyword and not category:
        return _err(CODE_EMPTY_INPUT, "请输入关键词或选择一个生活服务类别")

    if not location or "," not in str(location):
        return _err(CODE_INVALID_ARG, "参考点格式错误，应为“经度,纬度”")

    if radius not in RADIUS_OPTIONS:
        return _err(CODE_INVALID_ARG, "半径仅支持 500 m / 1 km / 3 km / 5 km")

    if isinstance(limit, bool) or not isinstance(limit, int) \
            or not LIMIT_MIN <= limit <= LIMIT_MAX:
        return _err(CODE_INVALID_ARG, "返回条数范围 1~20")

    if category is not None and category not in CATEGORY_OPTIONS:
        return _err(CODE_INVALID_ARG, "不支持的业务类别：%s" % category)

    try:
        result = amap_client.search_around(
            location=location,
            keyword=keyword,
            category=category,
            radius=radius,
            limit=limit,
        )
    except Exception as exc:  # 下游任何未预期异常都在这里收口
        return _err(CODE_API_FAIL, "查询服务暂时不可用：%s" % exc)

    if not isinstance(result, dict):
        return _err(CODE_API_FAIL, "查询服务返回格式异常")

    if result.get("code") != CODE_OK:
        return _fail_from_amap(result)

    return _ok(_normalize_list(result.get("data")))


def get_detail(poi_id):
    """
    按 poi_id 查询地点详情（详情页/收藏页补全信息用）。

    返回：{"code", "msg", "data": PoiDict}
    注意：详情接口不返回 distance / type / typecode，这三个字段为 None。
    """
    if not poi_id:
        return _err(CODE_INVALID_ARG, "poi_id 不能为空")

    try:
        result = amap_client.get_place_detail(poi_id)
    except Exception as exc:
        return _err(CODE_API_FAIL, "详情服务暂时不可用：%s" % exc)

    if not isinstance(result, dict):
        return _err(CODE_API_FAIL, "详情服务返回格式异常")

    if result.get("code") != CODE_OK:
        return _fail_from_amap(result)

    poi = _normalize_poi(result.get("data"))
    if poi is None:
        return _err(CODE_NO_RESULT, "未查询到该地点的详情信息")

    return _ok(poi)
