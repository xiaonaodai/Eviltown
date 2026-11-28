"""配置加载。"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent

# ${VAR} 或 ${VAR:-默认值}：环境变量未设置/为空时取默认值
_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


@dataclass
class WorldCfg:
    width: int = 240
    height: int = 160
    tile_px: int = 6
    field_stride: int = 1   # CA 场每 N tick 演化一次（调大可提速，1 为最精确）


@dataclass
class TimeCfg:
    ticks_per_day: int = 1440
    start_day: int = 1
    start_tick: int = 360
    speed: int = 1
    max_ticks_per_frame: int = 400


@dataclass
class LLMCfg:
    enabled: bool = True
    base_url: str = "http://127.0.0.1:8080/v1"
    model: str = "local-model"
    api_key: str = ""
    timeout: int = 20
    intensity: str = "realistic"
    # --- 生成类功能（M5 慢脑）：全部可关，不配密钥就自动走模板 ---
    language: str = "zh"      # 生成语言 zh/en（网页切语言时热更新）
    diary: bool = True        # 每天收尾为居民写一段日记
    chat: bool = False        # 聊天/说话交给 LLM 的总开关（默认关）
    chat_residents: int = 1   # 自动挑几个人开聊天；0 = 一个都不开
    # --- A2A 双回合对白：两居民相邻时让 LLM 写「A 说一句 → B 接一句」 ---
    # 默认关：关着时 sim 根本不建合成器，行为与旧版一致。
    a2a: bool = False
    a2a_min_interval: float = 6.0   # 两次生成的最小间隔（秒），防本地模型被压垮
    a2a_max_per_day: int = 120      # 每日生成上限；0 = 不限
    a2a_max_queue: int = 16         # 待生成队列上限，满了丢新请求（不排队、不阻塞 tick）
    a2a_max_tokens: int = 200       # 单次生成 token 上限（两句短话够用）


@dataclass
class RagCfg:
    """长期记忆召回（RAG）：把小镇历史写成可检索的句子，决策/日记前召回。

    红线：**全部可关**。enabled=False 时不写库、不召回，主循环行为与加这个
    功能之前一致（回归测试盯着这条）。
    """
    enabled: bool = True
    recall_k: int = 2          # 每次决策最多召回几条
    weight: float = 6.0        # 召回给候选行为加的最大软权重（分）：只调权重，不删候选
    embed: bool = False        # 调 /v1/embeddings 存向量；默认关（没网也能跑关键词）
    embed_model: str = ""      # 空 = 沿用 llm.model
    half_life_days: float = 7.0  # 时间衰减半衰期：一周前的记忆权重减半
    diary: bool = True         # 日记 prompt 里带 1~2 条「你还记得…」


@dataclass
class StorageCfg:
    db_path: str = "data/eviltown.db"
    reports_dir: str = "data/reports"
    record_events: bool = True


@dataclass
class ServerCfg:
    host: str = "127.0.0.1"
    port: int = 8000
    frame_interval_ms: int = 200


@dataclass
class FurnitureCfg:
    """建筑点位配置：由 web/furniture-editor.html 导出，是马桶/床位的**唯一来源**。

    没有这个文件 → 建筑内不生成任何马桶/床位（绝不回落到随机生成）。
    """
    points_path: str = "points.json"


@dataclass
class ReflectCfg:
    """日记复盘（reflection）→ 软偏好微调：日终把当天日记再喂一次 LLM，
    压成几条「明天更想/更不想干什么」的软偏好，叠加到决策打分上。

    红线：**默认关**。enabled=False 时不发请求、不写库、不动 journal_bias，
    主循环行为与加这个功能之前一致（回归测试盯着这条）。
    """
    enabled: bool = False
    max_items: int = 2          # 每天最多生效几条偏好
    bonus_cap: float = 6.0      # 单条 / 同类累计的封顶（分）：只调权重，不删候选
    # --- 层 2：性格微调（会**真的**改 OCEAN 六维）---
    # 为什么默认关：层 1 只改「明天更想干什么」的软权重，关掉即无痕；这一层改的是
    # 性格本身，会影响这个人之后**所有**决策。而模型从一篇日记里读出的「性格证据」
    # 并不牢靠 —— 开着跑一晚，全镇性格会被噪声推着漂移。所以它必须显式 opt-in，
    # 且只允许小幅（max_delta）、每天向出生基线回弹（regress），任何单日波动都攒不成
    # 另一种人。personality=False 时与层 1 完全一致：零额外请求、不碰 ocean。
    personality: bool = False
    max_delta: float = 0.03     # 单次单项最大改变（0.03 ≈ 量纲的 3%）
    regress: float = 0.05       # 每天先向出生基线回弹的比例（0=不回弹，1=立刻归位）


@dataclass
class Config:
    world: WorldCfg = field(default_factory=WorldCfg)
    population: int = 50
    time: TimeCfg = field(default_factory=TimeCfg)
    llm: LLMCfg = field(default_factory=LLMCfg)
    storage: StorageCfg = field(default_factory=StorageCfg)
    rag: RagCfg = field(default_factory=RagCfg)
    reflect: ReflectCfg = field(default_factory=ReflectCfg)
    server: ServerCfg = field(default_factory=ServerCfg)
    furniture: FurnitureCfg = field(default_factory=FurnitureCfg)


def _build(cls, data: dict[str, Any] | None):
    data = data or {}
    return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


def _expand_env(value: str) -> str:
    """展开字符串里的 ${VAR} / ${VAR:-默认值}：未设置或为空时取默认值，没有默认值则取空串。"""

    def repl(m: re.Match[str]) -> str:
        name, default = m.group(1), m.group(2)
        return os.environ.get(name) or (default if default is not None else "")

    return _ENV_RE.sub(repl, value)


def _expand_env_tree(node: Any) -> Any:
    """递归展开配置里的环境变量引用（字符串 / 字典 / 列表），其余类型原样返回。"""
    if isinstance(node, str):
        return _expand_env(node)
    if isinstance(node, dict):
        return {k: _expand_env_tree(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_expand_env_tree(v) for v in node]
    return node


def load_config(path: str | Path | None = None) -> Config:
    # .env 先读进来，下面 _expand_env 才能取到 ${EVILTOWN_LLM_KEY}。
    # 延迟导入：config 是底层模块，不在顶层依赖 agents。
    from .agents.llm_client import load_dotenv
    load_dotenv()
    path = Path(path) if path else ROOT / "config.yaml"
    raw: dict[str, Any] = {}
    if path.exists():
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw = _expand_env_tree(raw)     # ${VAR} / ${VAR:-默认} → 环境变量值（如 llm.api_key）
    return Config(
        world=_build(WorldCfg, raw.get("world")),
        population=raw.get("population", 50),
        time=_build(TimeCfg, raw.get("time")),
        llm=_build(LLMCfg, raw.get("llm")),
        storage=_build(StorageCfg, raw.get("storage")),
        reflect=_build(ReflectCfg, raw.get("reflect")),
        server=_build(ServerCfg, raw.get("server")),
        furniture=_build(FurnitureCfg, raw.get("furniture")),
    )
