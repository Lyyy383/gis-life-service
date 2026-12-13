# -*- coding: utf-8 -*-
"""
common.py —— 五个服务共用的统一口径（成员五）

存在的理由：错误码、类别、半径、条数、PoiDict 字段是“只认一处”的口径
（需求报告 2.3 + 契约冻结），五个服务各自再写一份迟早会改歪。
此处只放常量与返回结构构造函数，不放任何业务逻辑。
"""

# ---- 统一错误码（冻结，见 docs/service_contract.md） ----
CODE_OK = 0
CODE_NO_RESULT = 6
CODE_EMPTY_INPUT = 100
CODE_INVALID_ARG = 101
CODE_API_FAIL = 102
CODE_DB_FAIL = 103
CODE_ALREADY_FAVORITED = 104
CODE_NOT_FAVORITED = 105

# ---- 统一口径（需求报告 2.3，不得各自改） ----
RADIUS_OPTIONS = (500, 1000, 3000, 5000)          # 四档，默认 1000
CATEGORY_OPTIONS = ("餐饮", "购物", "医疗", "交通", "生活服务", "休闲娱乐")
CATEGORY_WITH_OTHER = set(CATEGORY_OPTIONS) | {"其他"}   # 接口可能映射出“其他”
LIMIT_MIN = 1
LIMIT_MAX = 20                                    # 单次 ≤20，页面只用 10 / 20

# ---- PoiDict 13 字段（顺序即契约顺序） ----
POI_FIELDS = (
    "poi_id", "name", "category", "type", "typecode", "address",
    "distance", "location", "tel", "rating", "business_hours",
    "today_hours", "amap_url",
)


def ok(data, msg="success"):
    return {"code": CODE_OK, "msg": msg, "data": data}


def err(code, msg):
    return {"code": code, "msg": msg, "data": []}
