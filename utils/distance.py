"""
utils/distance.py — 距离格式化（成员二创建）

⚠️ 仅用于**页面展示层**的距离数值格式化，不做距离计算。
距离计算由高德 API 返回，rank_service 负责排序，
本函数只负责把整数米转成用户可读的字符串。

来源：需求分析报告 2.3 节 ——
"<1000 m 显示'xxx m'；≥1000 m 显示'x.x km'"
存储与计算一律用"米"，只在展示层换算。
"""


def format_distance(meters: int | None) -> str:
    """
    将整数米转换为页面展示用的距离字符串。

    规则：
      - 为 None 或负数 → 返回 "距离未知"
      - < 1000 m       → "xxx m"
      - ≥ 1000 m       → "x.x km"（保留 1 位小数，去掉多余的 0）

    :param meters: 整数米值，通常来自高德 API 返回的 distance 字段
    :return: 展示用字符串
    """
    if meters is None or meters < 0:
        return "距离未知"

    if meters < 1000:
        return f"{meters} m"

    # ≥ 1000 m → x.x km（1 位小数）
    km = meters / 1000
    return f"{km:.1f} km"
