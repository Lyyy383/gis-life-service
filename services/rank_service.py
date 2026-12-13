# -*- coding: utf-8 -*-
"""
rank_service.py —— 排序与条数服务（成员五）

职责：
  1. sort_by_distance：按距离升序排列，距离缺失的置底，不修改传入列表；
  2. apply_limit    ：按 10 / 20 截断返回条数（单次不超过 20）。

口径（需求报告 2.3）：
  - 存储与计算一律用“米”，本服务不换算单位；
  - 单次返回 ≤20 条，超 20 条不做前端分页，用筛选收敛结果；
  - 排序只做距离单因子，加权推荐排序属于 recommend_service，两者不混。

依赖：不依赖 amap_client / db（纯内存处理）。
"""

from services.common import (
    CODE_INVALID_ARG,
    LIMIT_MAX,
    LIMIT_MIN,
    err,
    ok,
)


def _ok(data, msg="success"):
    return ok(data, msg)


def _err(code, msg):
    return err(code, msg)


def _distance_key(poi):
    """
    取排序键：距离缺失或用非数值的置底。

    返回 (是否无距离, 距离值)：False 排前、True 排后，
    Python 的 sort 稳定，距离相同的点位保持原有先后。
    """
    distance = poi.get("distance") if isinstance(poi, dict) else None

    if isinstance(distance, bool) or not isinstance(distance, (int, float)):
        return (True, 0)
    if distance < 0:
        return (True, 0)
    return (False, distance)


def sort_by_distance(pois):
    """
    按距离升序排列。

    参数：pois —— PoiDict 列表（来自 search / filter）
    返回：{"code", "msg", "data": list[PoiDict]}，新列表，不改原列表

    处理规则：
      - distance 为 None / 非数值 / 负数 → 排在最后，不参与比较；
      - 距离相同的点位保持输入时的相对顺序；
      - 列表中的非字典项被跳过，不让整页崩。
    """
    if pois is None:
        return _err(CODE_INVALID_ARG, "待排序的地点列表为空，请先执行查询")
    if not isinstance(pois, list):
        return _err(CODE_INVALID_ARG, "待排序的地点列表格式错误")

    valid = [poi for poi in pois if isinstance(poi, dict)]
    return _ok(sorted(valid, key=_distance_key))


def apply_limit(pois, limit=LIMIT_MAX):
    """
    按条数截断结果。

    参数：
      pois  : PoiDict 列表
      limit : 1~20，页面只用 10 / 20，默认 20
    返回：{"code", "msg", "data": list[PoiDict]}，新列表（切片，不改原列表）

    说明：只截断不排序，调用顺序固定为 sort_by_distance → apply_limit。
    """
    if isinstance(limit, bool) or not isinstance(limit, int) \
            or not LIMIT_MIN <= limit <= LIMIT_MAX:
        return _err(CODE_INVALID_ARG, "返回条数范围 1~20")

    if pois is None:
        return _err(CODE_INVALID_ARG, "待截断的地点列表为空，请先执行查询")
    if not isinstance(pois, list):
        return _err(CODE_INVALID_ARG, "待截断的地点列表格式错误")

    return _ok(list(pois[:limit]))
