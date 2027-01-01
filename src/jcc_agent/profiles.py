"""Multi-mode and multi-season profile system for Golden Spatula.

Separates two orthogonal axes:
- ModeProfile:   gameplay & economy rules (standard, hyper_roll, fortunes_favor, double_up, or custom)
- SeasonProfile: set-specific template directories, comp configs, data cache, and item aliases/recipes
                 (current main set vs return/nostalgia sets like 天选福星, 双城之战, 符文大陆传奇)

Combining them via `resolve_profile(game_mode, season)` produces a `RuntimeProfile`
with layered region overrides (defaults -> global calibration -> season -> mode -> explicit CLI path)
so users calibrate their phone once and only override what differs per mode/season.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .config import CompConfig
from .regions import DEFAULT_REGIONS, Region

PROFILES_ROOT = Path("profiles")


@dataclass
class ModeProfile:
    name: str
    label: str
    has_interest: bool = True
    interest_cap: int = 50
    can_buy_xp: bool = True
    max_hp: int = 100
    roll_below_hp: int | None = None
    slam_component_limit: int = 6
    slam_from_stage: int = 4
    extra_roll_above_gold: int | None = None
    level_plan_override: dict[str, list[int]] | None = None
    opponent_count: int = 7
    notes: str = ""


@dataclass
class SeasonProfile:
    season_id: str
    label: str
    data_source: str = "dataj"              # "dataj" | "local"
    item_aliases: dict[str, str] = field(default_factory=dict)
    extra_recipes: dict[str, str] = field(default_factory=dict)  # "compA+compB" -> completed item
    notes: str = ""

    def parsed_extra_recipes(self) -> dict[tuple[str, str], str]:
        out: dict[tuple[str, str], str] = {}
        for key, result in self.extra_recipes.items():
            parts = [p.strip() for p in key.split("+")]
            if len(parts) == 2 and parts[0] and parts[1]:
                a, b = parts
                pair = (a, b) if a <= b else (b, a)
                out[pair] = result.strip()
        return out


BUILTIN_MODES: dict[str, ModeProfile] = {
    "standard": ModeProfile(
        name="standard",
        label="常规模式（排位/匹配/人机）",
        has_interest=True,
        interest_cap=50,
        can_buy_xp=True,
        max_hp=100,
        roll_below_hp=None,
        slam_component_limit=6,
        slam_from_stage=4,
        opponent_count=7,
        notes="标准 100 血、50 利息上限、手动买经验升人口。",
    ),
    "hyper_roll": ModeProfile(
        name="hyper_roll",
        label="狂暴模式",
        has_interest=False,
        interest_cap=0,
        can_buy_xp=False,
        max_hp=20,
        roll_below_hp=6,
        slam_component_limit=3,
        slam_from_stage=2,
        extra_roll_above_gold=2,
        opponent_count=7,
        notes="20 血上限、无利息、自动升人口禁买经验，有钱即积极买牌/合装/搜牌。",
    ),
    "fortunes_favor": ModeProfile(
        name="fortunes_favor",
        label="恭喜发财 / 福星高照",
        has_interest=True,
        interest_cap=50,
        can_buy_xp=True,
        max_hp=100,
        roll_below_hp=28,
        slam_component_limit=4,
        slam_from_stage=3,
        level_plan_override={"2": [5, 0], "3": [7, 10], "4": [9, 10], "5": [10, 0]},
        opponent_count=7,
        notes="高经济多装备节奏：优先速 9/10 人口，4 散件起积极合装防止爆装备栏。",
    ),
    "double_up": ModeProfile(
        name="double_up",
        label="双人作战",
        has_interest=True,
        interest_cap=50,
        can_buy_xp=True,
        max_hp=100,
        roll_below_hp=20,
        slam_component_limit=5,
        slam_from_stage=4,
        opponent_count=6,
        notes="双人共享血量（1 血保底机制），敌方共 6 名对手；建议在 mode regions 中覆盖血条与侧边栏坐标。",
    ),
}

BUILTIN_SEASONS: dict[str, SeasonProfile] = {
    "current": SeasonProfile(
        season_id="current",
        label="当前主赛季",
        data_source="dataj",
        notes="默认使用仓库根目录 calibration/、config/comp.current.json 与 var/jcc-data.json。",
    ),
    "return_fuxing": SeasonProfile(
        season_id="return_fuxing",
        label="返场·天选福星",
        data_source="local",
        item_aliases={
            "炽天使之拥": "蓝霸符",
            "复活甲": "夜之锋刃",
            "守护天使": "夜之锋刃",
            "水银饰带": "水银",
            "疾射火炮": "红霸符",
            "卢登的回声": "斯塔提克电刃",
            "基克的先驱": "斯特拉克的挑战护手",
            "能量圣杯": "适应性头盔",
            "伏击之爪": "破防者",
        },
        notes="天选福星返场独立目录，隔离棋子/装备模板与阵容配置，兼容旧赛季装备名称。",
    ),
    "return_s6": SeasonProfile(
        season_id="return_s6",
        label="返场·双城之战",
        data_source="local",
        item_aliases={
            "复活甲": "夜之锋刃",
            "守护天使": "夜之锋刃",
            "女妖之爪": "破防者",
            "女妖之沉默": "破防者",
            "能量圣杯": "适应性头盔",
            "基克的先驱": "斯特拉克的挑战护手",
            "疾射火炮": "红霸符",
            "冰霜之心": "圣盾使的誓约",
        },
        notes="双城之战返场独立目录，隔离棋子/装备模板与阵容配置。",
    ),
    "return_s9": SeasonProfile(
        season_id="return_s9",
        label="返场·符文大陆传奇",
        data_source="local",
        item_aliases={
            "疾射火炮": "红霸符",
            "基克的先驱": "斯特拉克的挑战护手",
            "能量圣杯": "适应性头盔",
            "圣杯": "适应性头盔",
            "破防者": "破防者",
        },
        notes="符文大陆传奇返场独立目录，隔离棋子/装备模板与阵容配置。",
    ),
}

_MODE_FIELDS = {f.name for f in fields(ModeProfile)}
_SEASON_FIELDS = {f.name for f in fields(SeasonProfile)}


@dataclass
class RuntimeProfile:
    mode: ModeProfile
    season: SeasonProfile
    comp_path: Path
    templates_dir: Path
    item_templates_dir: Path
    data_cache_path: Path
    region_layers: list[Path]

    def load_regions(self, explicit_path: str | Path | None = None) -> dict[str, Region]:
        """Load regions by layering defaults -> base -> season -> mode -> explicit override."""
        regions = dict(DEFAULT_REGIONS)
        layers = list(self.region_layers)
        if explicit_path:
            ep = Path(explicit_path)
            if ep not in layers:
                layers.append(ep)
        for p in layers:
            if p.exists():
                raw = json.loads(p.read_text(encoding="utf-8"))
                for k, v in raw.items():
                    regions[k] = Region(*v)
        return regions

    def effective_comp(self, comp: CompConfig) -> CompConfig:
        """Return a copy of CompConfig with ModeProfile rule overrides applied."""
        return CompConfig(
            name=comp.name,
            units=list(comp.units),
            level_plan=(
                dict(self.mode.level_plan_override)
                if self.mode.level_plan_override is not None
                else dict(comp.level_plan)
            ),
            roll_below_hp=(
                self.mode.roll_below_hp
                if self.mode.roll_below_hp is not None
                else comp.roll_below_hp
            ),
            interest_cap=0 if not self.mode.has_interest else min(comp.interest_cap, self.mode.interest_cap),
            augment_keywords=list(comp.augment_keywords),
        )


def list_modes(root: Path = PROFILES_ROOT) -> dict[str, ModeProfile]:
    modes = dict(BUILTIN_MODES)
    modes_dir = root / "modes"
    if modes_dir.exists():
        for p in sorted(modes_dir.glob("*/mode.json")):
            raw = json.loads(p.read_text(encoding="utf-8"))
            filtered = {k: v for k, v in raw.items() if k in _MODE_FIELDS}
            filtered.setdefault("name", p.parent.name)
            filtered.setdefault("label", p.parent.name)
            modes[filtered["name"]] = ModeProfile(**filtered)
    return modes


def list_seasons(root: Path = PROFILES_ROOT) -> dict[str, SeasonProfile]:
    seasons = dict(BUILTIN_SEASONS)
    seasons_dir = root / "seasons"
    if seasons_dir.exists():
        for p in sorted(seasons_dir.glob("*/season.json")):
            raw = json.loads(p.read_text(encoding="utf-8"))
            filtered = {k: v for k, v in raw.items() if k in _SEASON_FIELDS}
            filtered.setdefault("season_id", p.parent.name)
            filtered.setdefault("label", p.parent.name)
            seasons[filtered["season_id"]] = SeasonProfile(**filtered)
    return seasons


def get_mode(name: str = "standard", root: Path = PROFILES_ROOT) -> ModeProfile:
    modes = list_modes(root)
    if name not in modes:
        known = ", ".join(sorted(modes.keys()))
        raise ValueError(f"unknown game mode {name!r}; available: {known}")
    return modes[name]


def get_season(season_id: str = "current", root: Path = PROFILES_ROOT) -> SeasonProfile:
    seasons = list_seasons(root)
    if season_id not in seasons:
        known = ", ".join(sorted(seasons.keys()))
        raise ValueError(
            f"unknown season {season_id!r}; available: {known} "
            f"(or run: jcc-agent profile init-season {season_id})"
        )
    return seasons[season_id]


def resolve_profile(
    game_mode: str = "standard",
    season: str = "current",
    root: Path = PROFILES_ROOT,
) -> RuntimeProfile:
    """Resolve ModeProfile + SeasonProfile into concrete isolated asset paths."""
    mode_obj = get_mode(game_mode, root=root)
    season_obj = get_season(season, root=root)

    region_layers: list[Path] = [Path("calibration/regions.json")]

    if season_obj.season_id == "current":
        default_comp = Path("config/comp.current.json")
        if not default_comp.exists():
            default_comp = Path("config/comp.example.json")
        templates_dir = Path("calibration/templates")
        item_templates_dir = Path("calibration/item_templates")
        data_cache_path = Path("var/jcc-data.json")
    else:
        sdir = root / "seasons" / season_obj.season_id
        default_comp = sdir / "comp.json"
        templates_dir = sdir / "templates"
        item_templates_dir = sdir / "item_templates"
        data_cache_path = Path("var/seasons") / season_obj.season_id / "jcc-data.json"
        region_layers.append(sdir / "regions.json")

    if mode_obj.name != "standard":
        region_layers.append(root / "modes" / mode_obj.name / "regions.json")

    return RuntimeProfile(
        mode=mode_obj,
        season=season_obj,
        comp_path=default_comp,
        templates_dir=templates_dir,
        item_templates_dir=item_templates_dir,
        data_cache_path=data_cache_path,
        region_layers=region_layers,
    )


def init_season(
    season_id: str,
    label: str = "",
    base: str = "current",
    root: Path = PROFILES_ROOT,
) -> Path:
    """Scaffold an isolated directory for a new or returning season."""
    clean = season_id.strip()
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        raise ValueError(f"invalid season_id: {season_id!r}")
    sdir = root / "seasons" / clean
    (sdir / "templates").mkdir(parents=True, exist_ok=True)
    (sdir / "item_templates").mkdir(parents=True, exist_ok=True)

    base_season = BUILTIN_SEASONS.get(base, BUILTIN_SEASONS["current"])
    profile = SeasonProfile(
        season_id=clean,
        label=label or clean,
        data_source="local" if clean != "current" else "dataj",
        item_aliases=dict(base_season.item_aliases),
        extra_recipes=dict(base_season.extra_recipes),
        notes=f"Scaffolded from {base}. Put season templates in templates/ and comp in comp.json.",
    )
    (sdir / "season.json").write_text(
        json.dumps(asdict(profile), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    regions_file = sdir / "regions.json"
    if not regions_file.exists():
        regions_file.write_text("{}\n", encoding="utf-8")

    comp_file = sdir / "comp.json"
    if not comp_file.exists():
        example = Path("config/comp.example.json")
        if example.exists():
            comp_file.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            comp_file.write_text(
                json.dumps(asdict(CompConfig(name=f"{clean}-comp")), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
    return sdir


def init_mode(
    mode_name: str,
    label: str = "",
    base: str = "standard",
    root: Path = PROFILES_ROOT,
) -> Path:
    """Scaffold a custom ModeProfile directory with editable mode.json and regions.json."""
    clean = mode_name.strip()
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        raise ValueError(f"invalid mode name: {mode_name!r}")
    base_mode = get_mode(base, root=root)
    mdir = root / "modes" / clean
    mdir.mkdir(parents=True, exist_ok=True)

    custom = ModeProfile(
        name=clean,
        label=label or clean,
        has_interest=base_mode.has_interest,
        interest_cap=base_mode.interest_cap,
        can_buy_xp=base_mode.can_buy_xp,
        max_hp=base_mode.max_hp,
        roll_below_hp=base_mode.roll_below_hp,
        slam_component_limit=base_mode.slam_component_limit,
        slam_from_stage=base_mode.slam_from_stage,
        extra_roll_above_gold=base_mode.extra_roll_above_gold,
        level_plan_override=(
            dict(base_mode.level_plan_override) if base_mode.level_plan_override else None
        ),
        opponent_count=base_mode.opponent_count,
        notes=f"Custom mode cloned from {base}.",
    )
    (mdir / "mode.json").write_text(
        json.dumps(asdict(custom), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    regions_file = mdir / "regions.json"
    if not regions_file.exists():
        regions_file.write_text("{}\n", encoding="utf-8")
    return mdir
