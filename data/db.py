# -*- coding: utf-8 -*-
"""
db.py —— 收藏持久化 SQLite 封装模块（成员三交付）

归属：城市周边生活服务智能查询推荐系统 · 成员三（数据库）
下游使用方：成员五 favorite_service 通过本模块访问 favorite 表

设计口径（与《收藏持久化数据库设计》文档一致）：
  1. 无登录模块，不建用户表，用 session_id 标识临时会话；
  2. 高德 POI 不全量落库，只用 poi_id 做外部关联；
  3. (session_id, poi_id) 联合唯一，防止同一会话重复收藏；
  4. 收藏表只存 5 列：session_id、poi_id、category、distance、collect_time。

函数契约（冻结，签名与返回值不再变更）：
  init_db(db_path=None)            -> None
  add_favorite(...)                -> bool   True=新增成功，False=已收藏过
  list_favorites(...)              -> list[dict]   按 collect_time 倒序
  remove_favorite(...)             -> int    删除行数（1 成功 / 0 原本不存在）
  is_favorited(...)                -> bool
  get_categories(...)              -> list[str]

约束（必须遵守）：
  - 短连接：每次操作新建连接，用完即关，不长期持有文件锁；
  - init_db 可重复执行（IF NOT EXISTS），重复调用不报错、不破坏数据；
  - 新增用 INSERT OR IGNORE，结果用 changes() 判断，不靠先查再插；
  - 所有 SQL 一律使用 ? 参数绑定，禁止把变量拼进 SQL 字符串；
  - repo 层只做读写，不做业务判断；数据库异常（sqlite3.Error）向上抛出，
    由 favorite_service 统一收口转换为 code/msg，本模块不吞异常。
"""

import os
import sqlite3

# ---------------------------------------------------------------------------
# 数据库文件路径
# ---------------------------------------------------------------------------
# 默认在程序当前工作目录下生成 favorite.db；成员五可通过两种方式指定正式路径：
#   方式一：调用 init_db(db_path="xxx.db") 时传入；
#   方式二：在 import 后修改模块全局变量 db.DEFAULT_DB_PATH。
# 这样本模块不依赖尚未定稿的 utils/config，避免跨人耦合。
DEFAULT_DB_PATH = "favorite.db"


def _resolve_path(db_path):
    """把 None 解析为默认路径，避免每个函数都写一遍判空。"""
    return db_path if db_path is not None else DEFAULT_DB_PATH


def _connect(db_path):
    """
    创建一个短连接并返回。

    - 统一设置 row_factory = sqlite3.Row，使查询结果可按列名取值，
      转成 dict 后键名与表字段完全一致；
    - 设置 5 秒 busy_timeout，降低多会话并发写时 database is locked 的概率；
    - 不在此处建表，建表由 init_db 显式负责，职责单一。
    """
    conn = sqlite3.connect(_resolve_path(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------------------
# 建表脚本（与 favorite.sql 保持一致，修改时两处同步）
# ---------------------------------------------------------------------------
_DDL = """
-- 收藏表：5 个字段，联合主键拦截同一会话重复收藏同一地点
CREATE TABLE IF NOT EXISTS favorite (
    session_id   TEXT    NOT NULL CHECK (session_id <> ''),
    poi_id       TEXT    NOT NULL CHECK (poi_id <> ''),
    category     TEXT    NOT NULL,
    distance     INTEGER          CHECK (distance IS NULL OR distance >= 0),
    collect_time TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    CONSTRAINT pk_favorite PRIMARY KEY (session_id, poi_id)
);

-- 索引 1：收藏页默认列表（会话 + 时间倒序，poi_id 保证同秒次序稳定）
CREATE INDEX IF NOT EXISTS idx_fav_session_time
    ON favorite (session_id, collect_time DESC, poi_id DESC);

-- 索引 2：收藏页类别筛选（会话 + 类别 + 时间倒序）
CREATE INDEX IF NOT EXISTS idx_fav_session_category
    ON favorite (session_id, category, collect_time DESC, poi_id DESC);
"""


def init_db(db_path=None):
    """
    建库并执行建表与索引脚本。

    可重复执行：所有对象均带 IF NOT EXISTS，二次调用不会报错，
    也不会清空或改写已有数据。程序启动时调用一次即可。

    路径同步：若传入 db_path，则同时更新模块全局 DEFAULT_DB_PATH，
    使后续 add_favorite / list_favorites 等不接收 db_path 的函数
    也作用于同一个库文件，避免“建表在 A 库、写数据在 B 库”的脱节。
    数据库异常时向外抛出 sqlite3.Error，由调用方处理。
    """
    global DEFAULT_DB_PATH
    if db_path is not None:
        DEFAULT_DB_PATH = db_path
    conn = _connect(None)
    try:
        conn.executescript(_DDL)
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------
def _last_changes(conn):
    """
    读取上一条语句影响的行数，等价于 SQLite 的 changes() 函数。

    注意：必须与目标语句在同一个连接上、且在目标语句之后立即调用，
    中途不能有其他写语句，否则读到的会是别的语句的计数。
    不使用 conn.total_changes（连接级累计值，会被前序语句污染）。
    """
    return conn.execute("SELECT changes()").fetchone()[0]


def _validate_add_args(session_id, poi_id, category, distance):
    """
    新增收藏前的参数预校验。

    为什么需要这一层：新增使用 INSERT OR IGNORE，它会把主键冲突、CHECK 违规、
    NOT NULL 违规统统静默忽略，只返回 0 行。这对“重复收藏”是期望行为，但对
    “空 session_id / 缺 category”这类非法输入，静默返回 False 会与“已收藏过”
    混淆，且无法被上层区分。因此在执行 SQL 之前先镜像数据库约束做一次校验，
    非法输入直接抛 sqlite3.IntegrityError，由 favorite_service 收口为可读提示。

    注意：这里只做“非空 / 非负”这类数据完整性校验，不做类别枚举、距离上限等
    业务判断（那些属于 service 层），不违反 repo 不做业务逻辑的分层约定。
    """
    if session_id is None or session_id == "":
        raise sqlite3.IntegrityError("session_id 不能为空")
    if poi_id is None or poi_id == "":
        raise sqlite3.IntegrityError("poi_id 不能为空")
    if category is None or category == "":
        raise sqlite3.IntegrityError("category 不能为空")
    if distance is not None:
        # bool 是 int 的子类，先排除；只接受非负整数
        if isinstance(distance, bool) or not isinstance(distance, int) or distance < 0:
            raise sqlite3.IntegrityError("distance 必须为非负整数或 None")


# ---------------------------------------------------------------------------
# 对外接口
# ---------------------------------------------------------------------------
def add_favorite(session_id, poi_id, category, distance=None):
    """
    新增一条收藏。

    参数：
      session_id : 会话标识（由页面生成的 UUID4 字符串）
      poi_id     : 高德 POI 编号
      category   : 类别快照（6 类之一）
      distance   : 距参考点距离，单位米；接口未返回时传 None
    返回：
      True  -> 新增成功
      False -> 该会话已收藏过该 POI（被联合主键拦截，INSERT OR IGNORE 静默忽略）
    异常：
      sqlite3.Error（如 session_id 为空字符串违反 CHECK）向上抛出，由 service 收口。

    实现要点：用 INSERT OR IGNORE 让数据库唯一约束做最终裁决，
    再用 changes() 区分“真的写入”还是“已存在”，避免先查再插的竞态。
    """
    # 先做参数完整性校验：INSERT OR IGNORE 会吞掉 CHECK/NOT NULL 违规，
    # 这里提前拦截并抛 IntegrityError，使非法输入可被上层区分（见 _validate_add_args）。
    _validate_add_args(session_id, poi_id, category, distance)

    sql = (
        "INSERT OR IGNORE INTO favorite "
        "(session_id, poi_id, category, distance) VALUES (?, ?, ?, ?)"
    )
    conn = _connect(None)
    try:
        # 所有变量均通过 ? 绑定，不拼接字符串，杜绝注入
        conn.execute(sql, (session_id, poi_id, category, distance))
        conn.commit()
        inserted = _last_changes(conn)
    finally:
        conn.close()
    return inserted == 1


def list_favorites(session_id, category=None):
    """
    查询某会话的收藏列表，按收藏时间倒序返回。

    参数：
      session_id : 会话标识
      category   : None 或空字符串时查全部；否则只返回该类别
    返回：
      list[dict]，每个 dict 键名固定为
      session_id / poi_id / category / distance / collect_time；
      空结果返回 []（不返回 None），页面据此显示空状态。
    排序：collect_time DESC, poi_id DESC
      —— collect_time 精确到秒，同秒内用 poi_id 做次排序键保证次序稳定。
    """
    if category is None or category == "":
        sql = (
            "SELECT session_id, poi_id, category, distance, collect_time "
            "FROM favorite WHERE session_id = ? "
            "ORDER BY collect_time DESC, poi_id DESC"
        )
        params = (session_id,)
    else:
        sql = (
            "SELECT session_id, poi_id, category, distance, collect_time "
            "FROM favorite WHERE session_id = ? AND category = ? "
            "ORDER BY collect_time DESC, poi_id DESC"
        )
        params = (session_id, category)

    conn = _connect(None)
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()
    # sqlite3.Row 转成普通 dict，键名即列名，与表字段一一对应
    return [dict(r) for r in rows]


def remove_favorite(session_id, poi_id):
    """
    精确删除一条收藏。

    必须 (session_id, poi_id) 两个条件同时匹配，不按名称删除（名称会重名）。
    返回受影响行数：1=删除成功，0=本就不存在（幂等，不报错）。
    """
    sql = "DELETE FROM favorite WHERE session_id = ? AND poi_id = ?"
    conn = _connect(None)
    try:
        conn.execute(sql, (session_id, poi_id))
        conn.commit()
        deleted = _last_changes(conn)
    finally:
        conn.close()
    return deleted


def is_favorited(session_id, poi_id):
    """
    判断某会话是否已收藏某地点，用于详情页按钮文案。
    返回 True / False；查询走联合主键索引，命中后立即 LIMIT 1。
    """
    sql = "SELECT 1 FROM favorite WHERE session_id = ? AND poi_id = ? LIMIT 1"
    conn = _connect(None)
    try:
        row = conn.execute(sql, (session_id, poi_id)).fetchone()
    finally:
        conn.close()
    return row is not None


def get_categories(session_id):
    """
    返回某会话收藏中出现过的全部类别（去重、按类别名排序），
    用于渲染收藏页的类别筛选下拉，避免下拉中出现空选项。
    """
    sql = (
        "SELECT DISTINCT category FROM favorite "
        "WHERE session_id = ? ORDER BY category"
    )
    conn = _connect(None)
    try:
        rows = conn.execute(sql, (session_id,)).fetchall()
    finally:
        conn.close()
    return [r["category"] for r in rows]
