import os
import requests
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv
from urllib.parse import urlencode


# =========================
# 1. 基础配置
# =========================

# 从当前 Python 文件所在目录读取 .env，避免工作目录不同导致读取失败
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

AMAP_KEY = os.getenv("AMAP_KEY")

# 高德 POI 搜索 V5
AMAP_AROUND_URL = "https://restapi.amap.com/v5/place/around"
AMAP_DETAIL_URL = "https://restapi.amap.com/v5/place/detail"

CATEGORY_MAP = {
    "餐饮": "050000",
    "购物": "060000",
    "医疗": "090000",
    "交通": "150000",
    "生活服务": "070000",
    "休闲娱乐": "080000"
}

ALLOWED_RADIUS = [500, 1000, 3000, 5000]
MAX_LIMIT = 20


# =========================
# 2. 通用辅助函数
# =========================

def make_error(code, msg):
    return {
        "code": code,
        "msg": msg,
        "data": []
    }


def get_category(typecode):
    """根据高德 POI 类型编码映射为系统六大类别"""

    if not typecode:
        return "其他"

    prefix = str(typecode)[:2]

    prefix_map = {
        "05": "餐饮",
        "06": "购物",
        "09": "医疗",
        "15": "交通",
        "07": "生活服务",
        "08": "休闲娱乐"
    }

    return prefix_map.get(prefix, "其他")


def make_amap_url(poi):
    """生成高德地图网页跳转链接"""

    location = poi.get("location")
    name = poi.get("name", "")

    if not location:
        return None

    params = urlencode({
        "position": location,
        "name": name
    })

    return f"https://uri.amap.com/marker?{params}"


def safe_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def request_amap(url, params):
    """统一处理高德请求及错误"""

    if not AMAP_KEY:
        return None, make_error(
            1, "未配置 AMAP_KEY，请检查 .env 文件"
        )

    try:
        response = requests.get(
            url,
            params=params,
            timeout=10
        )

        response.raise_for_status()
        result = response.json()

        if result.get("status") != "1":
            return None, make_error(
                5,
                f"高德接口报错：{result.get('info', '未知错误')} "
                f"({result.get('infocode', '')})"
            )

        return result, None

    except requests.exceptions.Timeout:
        return None, make_error(7, "请求高德接口超时")

    except requests.exceptions.ConnectionError:
        return None, make_error(8, "网络连接失败")

    except requests.exceptions.RequestException as e:
        return None, make_error(9, f"网络请求异常：{str(e)}")

    except ValueError:
        return None, make_error(9, "高德接口返回的数据不是有效 JSON")

    except Exception as e:
        return None, make_error(9, f"程序异常：{str(e)}")


# =========================
# 3. 周边搜索
# =========================

def search_around(
    location: str,
    keyword: str = "",
    category: Optional[str] = None,
    radius: int = 1000,
    limit: int = 20
):
    """
    周边 POI 搜索

    返回：
    {
        "code": 0,
        "msg": "success",
        "data": [...]
    }
    """

    if not location or "," not in location:
        return make_error(2, "location 格式错误")

    try:
        lng, lat = map(float, location.split(","))

        if not (-180 <= lng <= 180 and -90 <= lat <= 90):
            return make_error(2, "经纬度超出有效范围")

    except (ValueError, TypeError):
        return make_error(2, "location 必须为经度,纬度")

    if radius not in ALLOWED_RADIUS:
        return make_error(3, f"半径仅支持：{ALLOWED_RADIUS}")

    if limit < 1 or limit > MAX_LIMIT:
        return make_error(4, f"返回条数范围 1~{MAX_LIMIT}")

    if category and category not in CATEGORY_MAP:
        return make_error(10, "不支持的业务类别")

    params = {
        "key": AMAP_KEY,
        "location": location,
        "keywords": keyword.strip(),
        "radius": radius,
        "page_size": limit,
        "page_num": 1,
        "show_fields": "business"
    }

    # 只有用户选择类别时才传 types
    if category:
        params["types"] = CATEGORY_MAP[category]

    result, error = request_amap(AMAP_AROUND_URL, params)

    if error:
        return error

    pois = result.get("pois", [])

    if not pois:
        return {
            "code": 6,
            "msg": "请求成功，该范围内未找到匹配点位",
            "data": []
        }

    poi_list = []

    for poi in pois:

        business = poi.get("business") or {}

        typecode = poi.get("typecode")
        poi_location = poi.get("location")

        item = {
            "poi_id": poi.get("id"),
            "name": poi.get("name"),
            "category": get_category(typecode),
            "type": poi.get("type"),
            "typecode": typecode,
            "address": poi.get("address"),
            "distance": safe_int(poi.get("distance")),
            "location": poi_location,

            # 商业信息：没有数据时保留 None
            "tel": business.get("tel"),
            "rating": safe_float(business.get("rating")),
            "business_hours": business.get("opentime_week"),
            "today_hours": business.get("opentime_today"),

            # 高德地图网页链接
            "amap_url": make_amap_url(poi)
        }

        poi_list.append(item)

    # 自己排序，不能完全依赖高德返回顺序
    poi_list.sort(
        key=lambda x: (
            x["distance"] is None,
            x["distance"] if x["distance"] is not None else float("inf")
        )
    )

    return {
        "code": 0,
        "msg": "success",
        "data": poi_list
    }


# =========================
# 4. POI 详情查询
# =========================

def get_place_detail(poi_id: str):
    """
    根据 POI ID 查询地点详情

    详情页使用：
    电话、完整地址、营业时间、评分、高德地图链接
    """

    if not poi_id:
        return make_error(11, "poi_id 不能为空")

    params = {
        "key": AMAP_KEY,
        "id": poi_id,
        "show_fields": "business"
    }

    result, error = request_amap(AMAP_DETAIL_URL, params)

    if error:
        return error

    pois = result.get("pois", [])

    if not pois:
        return make_error(6, "未查询到该地点的详情信息")

    poi = pois[0]
    business = poi.get("business") or {}

    data = {
        "poi_id": poi.get("id"),
        "name": poi.get("name"),
        "category": get_category(poi.get("typecode")),
        "address": poi.get("address"),
        "tel": business.get("tel"),
        "rating": safe_float(business.get("rating")),
        "business_hours": business.get("opentime_week"),
        "today_hours": business.get("opentime_today"),
        "location": poi.get("location"),
        "amap_url": make_amap_url(poi)
    }

    return {
        "code": 0,
        "msg": "success",
        "data": data
    }