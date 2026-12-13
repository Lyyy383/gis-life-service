# -*- coding: utf-8 -*-
"""
filter_service.py —— 类别筛选服务（成员五）

职责：
  1. 从 search 返回的 PoiDict 列表中按 6 类生活服务类别做二次筛选；
  2. 支持单选与组合，保持输入顺序（距离升序由 search / rank 保证）；
  3. 不选类别（None / 空 / “不限”）时原样返回，不做任何过滤；
  4. 参数问题统一回 101，不抛原始异常。

依赖：不依赖 amap_client / db（纯内存过滤，不发请求、不查库）。
"""

from services.common import CATEGORY_OPTIONS, CODE_INVALID_ARG, err, ok

# 视为“不过滤”的取值
_NO_FILTER_VALUES = (None, "", "不限", "全部")


def _ok(data, msg="success"):
    return ok(data, msg)


def _err(code, msg):
    return err(code, msg)


def _normalize_categories(category):
    """
    把页面传来的类别参数统一成 list[str] 或 None（None = 不过滤）。

    - None / "" / "不限" / "全部" → None
    - "餐饮" → ["餐饮"]
    - ["餐饮", "购物"] / 元组 / 集合 → 去空去重后的列表
    - 其他类型 → TypeError（由调用方转成 101）
    """
    if category in _NO_FILTER_VALUES:
        return None

    if isinstance(category, str):
        return [category]

    if isinstance(category, (list, tuple, set)):
        categories = []
        for item in category:
            if item in _NO_FILTER_VALUES:
                continue
            if not isinstance(item, str):
                raise TypeError("类别项必须为字符串")
            if item not in categories:
                categories.append(item)
        return categories or None

    raise TypeError("类别参数应为字符串或字符串列表")


def filter_by_category(pois, category=None):
    """
    按类别筛选 POI 列表。

    参数：
      pois     : search_service.search() 返回的 list[PoiDict]
      category : 6 类之一、6 类的列表（组合），或 None（不限）
    返回：
      {"code", "msg", "data": list[PoiDict]}，data 为新列表，保持输入顺序

    口径说明：
      - 不属于 6 类的点位（amap_client 映射为“其他”）在指定类别时被排除，
        不选类别时保留——不替用户猜它属于哪一类；
      - 本函数只筛不排，顺序原样透传，距离升序仍由 rank_service 负责。
    """
    try:
        categories = _normalize_categories(category)
    except TypeError as exc:
        return _err(CODE_INVALID_ARG, "类别参数不合法：%s" % exc)

    if categories is not None:
        invalid = [c for c in categories if c not in CATEGORY_OPTIONS]
        if invalid:
            return _err(CODE_INVALID_ARG, "不支持的业务类别：%s" % "、".join(invalid))

    if pois is None:
        return _err(CODE_INVALID_ARG, "待筛选的地点列表为空，请先执行查询")

    if not isinstance(pois, list):
        return _err(CODE_INVALID_ARG, "待筛选的地点列表格式错误")

    if categories is None:
        return _ok(list(pois))

    wanted = set(categories)
    filtered = [
        poi for poi in pois
        if isinstance(poi, dict) and poi.get("category") in wanted
    ]
    return _ok(filtered)
