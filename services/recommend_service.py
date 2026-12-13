# -*- coding: utf-8 -*-
"""
recommend_service.py —— 加权推荐服务（成员五）

职责：
  1. 按需求报告 2.3 的固定权重给候选地点打分：
        score = 0.5 × 距离得分 + 0.3 × 类别偏好 + 0.2 × 评分
        距离得分 = 1 − 距离 / 半径
        类别偏好 = 命中用户常收藏类别记 1，否则 0.4
        评分得分 = 评分 / 5
  2. 取 Top-5；
  3. 每条生成一句推荐理由，且理由只能来自“实际达标”的得分分量，不写死文案。

依赖：不依赖 amap_client / db（纯内存计算）。
"""

from services.common import (
    CATEGORY_WITH_OTHER,
    CODE_INVALID_ARG,
    CODE_NO_RESULT,
    RADIUS_OPTIONS,
    err,
    ok,
)

# 权重固定（需求报告 2.3，不得改）
W_DISTANCE = 0.5
W_CATEGORY = 0.3
W_RATING = 0.2

CATEGORY_BASELINE = 0.4      # 未命中收藏偏好时的类别得分
RECOMMEND_TOP_N = 5          # 需求规定 N=5，第 6 条起不展示

# 理由门槛：分量达到该值才算“达标”，才允许写进推荐理由
DISTANCE_REASON_THRESHOLD = 0.5     # 距离在半径一半以内
RATING_REASON_THRESHOLD = 0.7       # 评分 ≥ 3.5
CATEGORY_REASON_SCORE = 1.0         # 命中常收藏类别

_ALLOWED_PREFERENCE = CATEGORY_WITH_OTHER


def _ok(data, msg="success"):
    return ok(data, msg)


def _err(code, msg):
    return err(code, msg)


def _as_number(value):
    """只接受真正的数值，字符串、布尔一律当缺失。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _distance_score(distance, radius):
    """距离得分 = 1 − 距离/半径，截断到 0~1；距离缺失记 0（不给分、不编造）。"""
    value = _as_number(distance)
    if value is None or value < 0:
        return 0.0
    return max(0.0, min(1.0, 1.0 - value / radius))


def _rating_score(rating):
    """评分得分 = 评分/5，截断到 0~1；评分缺失记 0（不按满分估）。"""
    value = _as_number(rating)
    if value is None:
        return 0.0
    return max(0.0, min(1.0, value / 5.0))


def _category_score(category, preferred):
    """
    类别偏好得分。

    - 用户没有任何收藏偏好（冷启动）→ 全部记 0.4，不假装有偏好；
    - 类别命中常收藏类别 → 1；否则 → 0.4。
    """
    if not preferred:
        return CATEGORY_BASELINE
    return 1.0 if category in preferred else CATEGORY_BASELINE


def _normalize_preferred(favorite_categories):
    """统一收藏偏好类别集合；非法取值抛 ValueError，由调用方转 101。"""
    if favorite_categories in (None, "", []):
        return set()

    if isinstance(favorite_categories, str):
        favorite_categories = [favorite_categories]

    if not isinstance(favorite_categories, (list, tuple, set)):
        raise TypeError("收藏偏好类别应为字符串或字符串列表")

    preferred = set()
    for item in favorite_categories:
        if item in (None, ""):
            continue
        if not isinstance(item, str) or item not in _ALLOWED_PREFERENCE:
            raise ValueError(str(item))
        preferred.add(item)
    return preferred


def _build_reason(distance_score, category_score, rating_score):
    """
    由得分来源拼推荐理由，只写“真的达标”的分量，按加权贡献从大到小取两项。

    达标门槛：
      - 距离：得分 ≥ 0.5（位于半个半径以内）
      - 类别：命中常收藏类别（= 1）
      - 评分：得分 ≥ 0.7（评分 ≥ 3.5）
    三项都不达标时给一句不含事实断言的兜底语，避免编造“距离近/评分高”。
    """
    candidates = []
    if distance_score >= DISTANCE_REASON_THRESHOLD:
        candidates.append((W_DISTANCE * distance_score, "距离近（半径一半以内）"))
    if category_score >= CATEGORY_REASON_SCORE:
        candidates.append((W_CATEGORY * category_score, "符合您常收藏的类别"))
    if rating_score >= RATING_REASON_THRESHOLD:
        candidates.append((W_RATING * rating_score, "评分较高"))

    if not candidates:
        return "各项得分均衡，综合推荐"

    candidates.sort(key=lambda item: item[0], reverse=True)
    return "、".join(text for _, text in candidates[:2])


def _rank_key(item):
    """推荐排序键：分数降序；同分时距离近的在前，距离缺失的置底。"""
    distance = item["poi"].get("distance")
    value = _as_number(distance)
    no_distance = value is None or value < 0
    return (-item["recommend_score"], no_distance, value if value is not None else 0)


def get_recommendations(pois, radius=1000, favorite_categories=None, top_n=RECOMMEND_TOP_N):
    """
    对候选地点加权打分并取 Top-N。

    参数：
      pois               : 候选 PoiDict 列表（一般来自 search → filter → rank）
      radius             : 本次查询半径（米），只用于距离得分归一化
      favorite_categories: 用户常收藏的类别（favorite_service 提供），可为空
      top_n              : 推荐条数，固定 5，第 6 条起不展示
    返回：
      {"code", "msg", "data": [
          {"poi": PoiDict,
           "recommend_score": float,          # 0~1
           "recommend_reason": str,           # 由得分来源生成
           "score_detail": {"distance": float, "category": float, "rating": float}}
      ]}
    """
    if radius not in RADIUS_OPTIONS:
        return _err(CODE_INVALID_ARG, "半径仅支持 500 m / 1 km / 3 km / 5 km")

    if isinstance(top_n, bool) or not isinstance(top_n, int) \
            or not 1 <= top_n <= RECOMMEND_TOP_N:
        return _err(CODE_INVALID_ARG, "推荐条数范围 1~%s" % RECOMMEND_TOP_N)

    try:
        preferred = _normalize_preferred(favorite_categories)
    except (TypeError, ValueError) as exc:
        return _err(CODE_INVALID_ARG, "收藏偏好类别不合法：%s" % exc)

    if pois is None:
        return _err(CODE_INVALID_ARG, "待推荐的地点列表为空，请先执行查询")
    if not isinstance(pois, list):
        return _err(CODE_INVALID_ARG, "待推荐的地点列表格式错误")

    candidates = []
    for poi in pois:
        if not isinstance(poi, dict):
            continue

        distance_score = _distance_score(poi.get("distance"), radius)
        category_score = _category_score(poi.get("category"), preferred)
        rating_score = _rating_score(poi.get("rating"))

        total = (W_DISTANCE * distance_score
                 + W_CATEGORY * category_score
                 + W_RATING * rating_score)

        candidates.append({
            "poi": poi,
            "recommend_score": round(total, 4),
            "recommend_reason": _build_reason(distance_score, category_score, rating_score),
            "score_detail": {
                "distance": round(distance_score, 4),
                "category": round(category_score, 4),
                "rating": round(rating_score, 4),
            },
        })

    if not candidates:
        return _err(CODE_NO_RESULT, "暂无可推荐的地点")

    candidates.sort(key=_rank_key)
    return _ok(candidates[:top_n])
