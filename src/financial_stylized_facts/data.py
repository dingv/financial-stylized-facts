"""Explicit time sampling; never join returns across missing grid points."""
from dataclasses import dataclass
from pathlib import Path
from numbers import Integral, Real

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class AnalysisConfig:
    frequency: str = "5min"
    timezone: str | None = None
    max_staleness: str = "0s"
    sampling: str = "grid"
    observation_unit: str | None = None
    session_policy: str = "date"
    max_lag: int = 30
    min_pairs: int = 20
    max_grid_points: int = 2_000_000
    price_type: str = "unspecified"
    allow_missing_prices: bool = False
    aggregation_factors: tuple[int, ...] = (1, 2, 3, 5, 10, 15, 20, 30, 40, 60)
    rms_window: int = 20
    burst_threshold: float = 3.0
    volatility_max_lag: int = 100
    stability_blocks: int = 4
    volume_kind: str = "none"
    volume_unit: str | None = None
    coarse_factor: int | str = "auto"
    conditional_model: str = "auto"
    garch_min_points: int = 500
    garch_max_points: int | None = None
    garch_max_segments: int | None = None
    garch_max_iter: int = 500
    garch_burn: int = 50
    bootstrap_reps: int = 399
    bootstrap_block_lengths: tuple[int, ...] = (10, 20, 40)
    bootstrap_seed: int = 20261103
    bootstrap_max_work: int | None = None
    dependence_inference: str = "hac"
    inference_max_lag: int = 10
    inference_min_pairs: int = 200
    hac_bandwidths: tuple[int, ...] = (10, 20, 40)
    inference_max_work: int | None = None
    first_passage: str = "on"
    first_passage_horizon: int = 20
    first_passage_thresholds: tuple[float, ...] = (1., 2., 3.)
    first_passage_unit: str = "sigma"
    first_passage_min_starts: int = 20
    first_passage_max_work: int | None = None
    long_memory: str = "on"
    long_memory_bandwidths: tuple[int, ...] = (0,10,20,40)
    long_memory_min_points: int = 512
    long_memory_max_windows: int | None = None
    long_memory_max_work: int | None = None

    intermittency_windows: tuple[int, ...] = (10, 20, 30, 40, 50, 60, 80, 100)
    intermittency_quantile: float | str = "auto"
    permutation_reps: int = 999
    permutation_max_work: int | None = None
    conditional_bootstrap_reps: int = 199
    conditional_bootstrap_max_work: int | None = None

    decay_bootstrap_reps: int = 1000
    decay_bootstrap_max_work: int | None = None

    ci_method: str = "auto"
    confidence_level: float = .95
    bootstrap_samples: int | None = None
    block_length: int | str | None = None
    hac_bandwidth: int | str = "auto"
    lag_adjustment: str = "holm"
    ci_sensitivity: bool = False
    sf1_lag_range: tuple[int, int] | str = "auto"
    sf1_weak_threshold: float = .05
    sf1_clear_threshold: float = .10
    conditional_mean: str = "constant"
    bootstrap_min_coverage: float = .95
    seasonality_day_start: str = "00:00"

    @property
    def include_hac_sensitivity(self):
        return self.ci_method == "auto" or self.ci_sensitivity

    @property
    def correlation_method(self):
        return "hac" if self.ci_method == "auto" else self.ci_method

    @property
    def ci_reps(self):
        if self.bootstrap_samples is not None:
            return self.bootstrap_samples
        return self.bootstrap_reps if self.ci_method == "auto" or self.bootstrap_reps != 399 else 1000

    def ci_block(self, n, default):
        if self.block_length == "cube_root" or (self.block_length is None and self.ci_method in ("mbb", "cbb")):
            return max(1, int(np.floor(np.cbrt(n))))
        return self.block_length or default

    def resolve_coarse_factor(self):
        """Resolve SF11 from sampling metadata, before examining any returns."""
        if self.coarse_factor != "auto":
            return int(self.coarse_factor), "explicit"
        step = pd.Timedelta(self.frequency)
        if self.sampling == "observations":
            if self.observation_unit in {"trading-day", "source-date-slot"} or (
                    self.observation_unit == "available-price-observation" and step == pd.Timedelta(days=1)):
                return 5, "daily_observations"
        elif step == pd.Timedelta(days=1):
            return 5, "daily_grid"
        elif pd.Timedelta(minutes=1) <= step < pd.Timedelta(hours=1) and step % pd.Timedelta(minutes=1) == pd.Timedelta(0):
            return 30, "minute_grid"
        return 30, "compatibility_fallback"

    def resolve_sf1_lag_range(self):
        """Choose the SF1 range from declared sampling metadata."""
        if self.sf1_lag_range != "auto":
            return tuple(self.sf1_lag_range), "explicit"
        if self.sampling == "grid" and pd.Timedelta(self.frequency) < pd.Timedelta(minutes=1):
            return (2, 10), "subminute_grid"
        if self.sampling == "observations" and self.observation_unit in {
                "trade", "trades", "tick", "ticks", "transaction", "quote-update"}:
            return (2, 10), "event_observations"
        return (1, 10), "include_first_lag"

    def limit(self, name):
        """Numeric bound for comparisons; None remains null in saved configuration."""
        value = getattr(self, name)
        return float("inf") if value is None else value

    def validate(self):
        if type(self.ci_sensitivity) is not bool:
            raise ValueError("ci_sensitivity 应为布尔值")
        if self.ci_method not in ("auto","hac","mbb","cbb") or self.lag_adjustment not in ("holm","bonferroni"):
            raise ValueError("无效的 ci_method 或 lag_adjustment")
        if not isinstance(self.confidence_level, Real) or not 0 < self.confidence_level < 1:
            raise ValueError("confidence_level 应介于 0 和 1 之间")
        if self.bootstrap_samples is not None and (type(self.bootstrap_samples) is not int or
                (self.bootstrap_samples != 0 and not 200 <= self.bootstrap_samples <= 10000)):
            raise ValueError("bootstrap_samples 为 0 或 200–10000")
        if self.block_length not in (None, "cube_root") and (type(self.block_length) is not int or not 1 <= self.block_length <= 10000):
            raise ValueError("block_length 为正整数或 cube_root")
        if self.hac_bandwidth != "auto" and (type(self.hac_bandwidth) is not int or not 0 <= self.hac_bandwidth <= 1000):
            raise ValueError("hac_bandwidth 为 0–1000 或 auto")

        windows = self.intermittency_windows
        if not isinstance(windows, (list, tuple)) or not windows or len(windows)>8 or any(isinstance(w,bool) or not isinstance(w,Integral) or not 2<=w<=10000 for w in windows) or list(windows)!=sorted(set(windows)):
            raise ValueError("intermittency_windows 为严格递增的 2–10000 整数，最多 8 项")
        quantile = self.intermittency_quantile
        if not (isinstance(quantile, str) and quantile == "auto") and not (
            isinstance(quantile, Real) and not isinstance(quantile, bool) and .9 <= quantile < 1
        ):
            raise ValueError("intermittency_quantile 应为 auto 或 [0.9, 1) 内的分位数")
        for name in ["permutation_reps", "conditional_bootstrap_reps", "decay_bootstrap_reps"]:
            value = getattr(self,name)
            if isinstance(value,bool) or not isinstance(value,Integral) or (value != 0 and not 99<=value<=9999):
                raise ValueError(f"{name} 为 0（关闭）或 99–9999")
        for name in (
            "garch_max_points", "garch_max_segments", "bootstrap_max_work", "inference_max_work",
            "first_passage_max_work", "long_memory_max_windows", "long_memory_max_work",
            "permutation_max_work", "conditional_bootstrap_max_work", "decay_bootstrap_max_work",
        ):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, Integral) or value < 1):
                raise ValueError(f"{name} requires a positive integer or None")
        if self.long_memory not in {"on", "off"}:
            raise ValueError("long_memory requires on/off")
        if isinstance(self.long_memory_min_points, bool) or not isinstance(self.long_memory_min_points, Integral) or self.long_memory_min_points < 128:
            raise ValueError("long_memory_min_points must be at least 128")
        bands = self.long_memory_bandwidths
        if not isinstance(bands,(list,tuple)) or not bands or len(bands)>6 or any(isinstance(q,bool) or not isinstance(q,Integral) or not 0<=q<=1000 for q in bands) or list(bands)!=sorted(set(bands)):
            raise ValueError("long_memory_bandwidths 必须为严格递增的 0–1000 整数，最多 6 项")
        for name in ["first_passage_horizon", "first_passage_min_starts"]:
            if isinstance(getattr(self,name),bool) or not isinstance(getattr(self,name),Integral):
                raise ValueError(f"{name} 必须为整数")
        if self.first_passage not in {"on","off"} or self.first_passage_unit not in {"sigma","log_return"}:
            raise ValueError("first_passage 为 on/off，first_passage_unit 为 sigma/log_return")
        if not 1<=self.first_passage_horizon<=2000 or self.first_passage_min_starts<2:
            raise ValueError("首达时间 horizon 为 1–2000，最少起点数至少 2，工作量上限为正")
        thresholds = self.first_passage_thresholds
        if not isinstance(thresholds,(list,tuple)) or not thresholds or len(thresholds)>4 or any(isinstance(x,bool) or not isinstance(x,Real) or not np.isfinite(x) or x<=0 for x in thresholds) or list(thresholds)!=sorted(set(thresholds)):
            raise ValueError("首达阈值必须为有限正数、严格递增，最多 4 项")
        if not isinstance(self.allow_missing_prices, bool):
            raise ValueError("allow_missing_prices 必须为布尔值")
        for name in ["max_lag", "min_pairs", "max_grid_points", "rms_window", "volatility_max_lag", "stability_blocks", "garch_min_points", "garch_max_iter", "garch_burn", "bootstrap_reps", "bootstrap_seed", "inference_max_lag", "inference_min_pairs"]:
            if isinstance(getattr(self, name), bool) or not isinstance(getattr(self, name), Integral):
                raise ValueError(f"{name} 必须为整数")
        if self.dependence_inference not in {"hac", "off"}:
            raise ValueError("dependence_inference 必须为 hac 或 off")
        if not 1 <= self.inference_max_lag <= 100 or self.inference_min_pairs < 20:
            raise ValueError("推断最大 lag 为 1–100，至少 20 个配对，工作量上限为正")
        bands = self.hac_bandwidths
        if not bands or len(bands)>4 or any(isinstance(x,bool) or not isinstance(x,Integral) or not 0<=x<=1000 for x in bands) or list(bands)!=sorted(set(bands)):
            raise ValueError("hac_bandwidths 为严格递增的 0–1000 整数，最多 4 项")
        if self.bootstrap_reps != 0 and not 200 <= self.bootstrap_reps <= 10000:
            raise ValueError("bootstrap_reps 为 0（关闭）或 200–10000")
        if self.bootstrap_seed < 0:
            raise ValueError("bootstrap_seed 不能为负，bootstrap_max_work 必须为正")
        coverage = self.bootstrap_min_coverage
        if not isinstance(coverage, Real) or isinstance(coverage, bool) or not 0 <= coverage <= 1:
            raise ValueError("bootstrap_min_coverage must be a fraction in [0, 1]")
        blocks = self.bootstrap_block_lengths
        if not blocks or len(blocks) > 6 or any(isinstance(x, bool) or not isinstance(x, Integral) or x < 2 or x > 10000 for x in blocks):
            raise ValueError("bootstrap_block_lengths 需为 2–10000 的整数，最多 6 项")
        if list(blocks) != sorted(set(blocks)):
            raise ValueError("bootstrap_block_lengths 必须严格递增")
        if self.conditional_model not in {"auto", "off", "garch", "seasonality", "both"}:
            raise ValueError("conditional_model 必须为 auto, off, garch, seasonality 或 both")
        import re
        if not isinstance(self.seasonality_day_start, str) or not re.fullmatch(
                r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", self.seasonality_day_start):
            raise ValueError("seasonality_day_start must use HH:MM")
        if self.conditional_mean not in {"constant", "ar1", "auto"}:
            raise ValueError("conditional_mean 必须为 constant、ar1 或 auto")
        if self.garch_min_points < 100 or (self.garch_max_points is not None and self.garch_max_points < self.garch_min_points):
            raise ValueError("GARCH 最少样本不能低于 100，最多样本必须不小于最少样本")
        if not 1 <= self.garch_max_iter <= 10000:
            raise ValueError("GARCH 段数必须为正，最大优化迭代为 1–10000")
        if not 0 <= self.garch_burn <= self.garch_min_points-4:
            raise ValueError("garch_burn 必须非负且至少保留 4 个最小样本段内的观测")
        if self.coarse_factor != "auto" and (
                isinstance(self.coarse_factor, bool) or not isinstance(self.coarse_factor, Integral)
                or not 2 <= self.coarse_factor <= 10000):
            raise ValueError("coarse_factor 必须为 auto 或 2–10000 的整数")
        if self.volume_kind not in {"none", "interval"}:
            raise ValueError("volume_kind 仅支持 none 或 interval，不接受累计量或未汇总逐笔量")
        if self.volume_kind == "interval" and (not self.volume_unit or not self.volume_unit.strip()):
            raise ValueError("区间成交量必须声明 volume_unit，例如 shares、contracts、USD")
        if self.volume_kind == "none" and self.volume_unit is not None:
            raise ValueError("volume_unit 只能与 volume_kind=interval 一起使用")
        if not 1 <= self.volatility_max_lag <= 2000 or not 2 <= self.stability_blocks <= 8:
            raise ValueError("volatility_max_lag 必须在 1–2000；stability_blocks 必须在 2–8")
        factors = self.aggregation_factors
        if not factors or len(factors) > 12 or any(isinstance(x, bool) or not isinstance(x, Integral) or x < 1 or x > 10000 for x in factors):
            raise ValueError("aggregation_factors 需为 1–10000 的正整数，最多 12 项")
        if list(factors) != sorted(set(factors)) or factors[0] != 1:
            raise ValueError("aggregation_factors 必须从 1 开始、严格递增")
        if self.rms_window < 2 or not np.isfinite(self.burst_threshold) or self.burst_threshold <= 0:
            raise ValueError("rms_window 至少为 2；burst_threshold 必须有限且为正")
        if self.sampling not in {"grid", "observations"}:
            raise ValueError("sampling 必须是 grid 或 observations")
        if self.session_policy not in {"date", "continuous"}:
            raise ValueError("session_policy 必须是 date 或 continuous")
        if self.max_lag < 1 or self.max_lag > 2000:
            raise ValueError("max_lag 必须在 1–2000 之间")
        thresholds = self.sf1_weak_threshold, self.sf1_clear_threshold
        if any(isinstance(v, bool) or not isinstance(v, Real) or not np.isfinite(v) for v in thresholds) or not (
                0 <= self.sf1_weak_threshold < self.sf1_clear_threshold <= 1):
            raise ValueError("SF1 阈值须满足 0 ≤ sf1_weak_threshold < sf1_clear_threshold ≤ 1")
        sf1_range = self.sf1_lag_range
        if sf1_range != "auto" and (
                not isinstance(sf1_range, (tuple, list)) or len(sf1_range) != 2
                or any(isinstance(lag, bool) or not isinstance(lag, Integral) for lag in sf1_range)
                or not 1 <= sf1_range[0] <= sf1_range[1] <= self.max_lag):
            raise ValueError("sf1_lag_range 需为 auto 或满足 1 ≤ 起点 ≤ 终点 ≤ max_lag 的整数对")
        if self.min_pairs < 2 or self.max_grid_points < 1:
            raise ValueError("min_pairs 至少为 2；max_grid_points 必须为正")
        if self.sampling == "observations" and not self.observation_unit:
            raise ValueError("observations 模式必须声明 observation_unit，例如 trading-day")
        if self.timezone:
            try:
                pd.Timestamp("2024-01-01").tz_localize(self.timezone)
            except Exception as exc:
                raise ValueError("无法识别 timezone") from exc
        try:
            step = pd.Timedelta(self.frequency)
            stale = pd.Timedelta(self.max_staleness)
        except (ValueError, TypeError) as exc:
            raise ValueError("frequency 和 max_staleness 必须是固定时长，例如 5min、30s") from exc
        if pd.isna(step) or pd.isna(stale) or step <= pd.Timedelta(0) or stale < pd.Timedelta(0):
            raise ValueError("采样间隔必须为正，价格沿用时长不能为负")


def _timestamps(values, timezone):
    if values.isna().any() or values.str.fullmatch(r"[+-]?\d+(\.\d+)?").any():
        raise ValueError("timestamp 需要明确的日期时间，不接受空值或未说明单位的数字时间")
    try:
        parsed = [pd.Timestamp(s) for s in values]
        if any(pd.isna(t) for t in parsed):
            raise ValueError("missing timestamp")
        aware = [t.tzinfo is not None for t in parsed]
        if any(aware) and not all(aware):
            raise ValueError("不能混用带时区和不带时区的 timestamp")
        if not any(aware):
            if timezone is None:
                raise ValueError("无时区的 timestamp 必须通过 timezone 明确时区")
            return pd.DatetimeIndex(parsed).tz_localize(timezone, ambiguous="raise", nonexistent="raise").tz_convert("UTC")
        return pd.to_datetime(values, format="mixed", utc=True)
    except Exception as exc:
        raise ValueError(f"timestamp 无效或时区不明确：{exc}") from exc


def read_prices(path: str | Path, config: AnalysisConfig) -> pd.DataFrame:
    """Read canonical CSV columns; all identifiers are preserved as strings."""
    config.validate()
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    if frame.empty or not {"timestamp", "price"}.issubset(frame.columns):
        raise ValueError("CSV 必须包含 timestamp、price，且至少有一行数据")
    frame["timestamp"] = _timestamps(frame["timestamp"], config.timezone)
    try:
        values = frame["price"]
        if config.allow_missing_prices:
            values = values.replace(r"^\s*$", np.nan, regex=True)
        frame["price"] = pd.to_numeric(values, errors="raise").astype(float)
    except (TypeError, ValueError) as exc:
        raise ValueError("price 必须为数值；请先明确处理源数据中的缺失值") from exc
    if np.isinf(frame["price"]).any() or (frame["price"] <= 0).any() or (not config.allow_missing_prices and frame["price"].isna().any()):
        raise ValueError("price 必须有限且大于零；空白价格仅在 allow_missing_prices=True 时保留，不自动删除异常行")
    if ("volume" in frame) != (config.volume_kind == "interval"):
        raise ValueError("含 volume 列时必须声明 volume_kind=interval 和 volume_unit；声明后也必须提供 volume 列")
    if "volume" in frame:
        try:
            frame["volume"] = pd.to_numeric(frame["volume"].replace(r"^\s*$", np.nan, regex=True), errors="raise").astype(float)
        except (TypeError, ValueError) as exc:
            raise ValueError("volume 必须为非负数值或空白（缺失）") from exc
        if np.isinf(frame["volume"]).any() or (frame["volume"] < 0).any():
            raise ValueError("volume 必须为有限非负数，缺失请留空，不能用零代替")
    for column, default in [("asset_id", "series"), ("path_id", "observed")]:
        if column not in frame:
            frame[column] = default
        if frame[column].str.strip().eq("").any():
            raise ValueError(f"{column} 不能留空")
    if "session_id" not in frame:
        if config.sampling == "grid" and config.session_policy == "date":
            frame["session_id"] = frame["timestamp"].dt.tz_convert(config.timezone or "UTC").dt.strftime("%Y-%m-%d")
        else:
            frame["session_id"] = "continuous"
    if frame["session_id"].str.strip().eq("").any():
        raise ValueError("session_id 不能留空")
    return frame


def sample_path(frame: pd.DataFrame, config: AnalysisConfig):
    """Sample a single asset/path, keeping session boundaries and grid gaps."""
    config.validate()
    if frame[["asset_id", "path_id"]].drop_duplicates().shape[0] != 1:
        raise ValueError("sample_path 每次只接受一个资产的一条路径")
    step, tolerance = pd.Timedelta(config.frequency), pd.Timedelta(config.max_staleness)
    chunks, duplicates, total = [], 0, 0
    for session, group in frame.groupby("session_id", sort=False):
        group = group.sort_values("timestamp", kind="stable")
        duplicate_count = int(group["timestamp"].duplicated().sum())
        duplicates += duplicate_count
        if config.volume_kind == "interval":
            if "volume" not in group:
                raise ValueError("缺少已声明的区间 volume")
            if duplicate_count:
                raise ValueError("区间 volume 不允许重复 timestamp；请先明确汇总价格和成交量")
            if config.sampling == "grid" and not group["timestamp"].eq(group["timestamp"].dt.floor(step)).all():
                raise ValueError("区间 volume 必须预先按 frequency 对齐到 UTC 网格端点，当前不自动重采样成交量")
        if config.sampling == "observations":
            if duplicate_count:
                raise ValueError("observations 模式不允许同一 session 出现重复 timestamp")
            sampled = group[["timestamp", "price"]].copy()
            sampled["age_seconds"] = 0.0
        else:
            # Stable ordering makes the last input row at a tie explicit.
            group = group.drop_duplicates("timestamp", keep="last")
            start = group["timestamp"].iloc[0].ceil(step)
            end = group["timestamp"].iloc[-1].floor(step)
            count = max(0, int((end - start) // step) + 1)
            if total + count > config.max_grid_points:
                raise ValueError("采样网格超过 max_grid_points；请增大间隔或缩短输入时段")
            if count == 0:
                continue
            grid = pd.DataFrame({"timestamp": pd.date_range(start, end, freq=step)})
            source = group[["timestamp", "price"]].rename(columns={"timestamp": "source_time"})
            sampled = pd.merge_asof(grid, source, left_on="timestamp", right_on="source_time", direction="backward", tolerance=tolerance)
            sampled["age_seconds"] = (sampled["timestamp"] - sampled["source_time"]).dt.total_seconds()
            sampled = sampled.drop(columns="source_time")
        if config.volume_kind == "interval":
            # Volume belongs to (t-step, t], never carry it along with a stale price.
            sampled = sampled.merge(group[["timestamp", "volume"]], on="timestamp", how="left", validate="one_to_one")
        total += len(sampled)
        if total > config.max_grid_points:
            raise ValueError("输入观测数超过 max_grid_points")
        sampled["session_id"] = str(session)
        sampled["carried"] = sampled["age_seconds"].gt(0) & sampled["price"].notna()
        sampled["log_return"] = np.log(sampled["price"]).diff()
        chunks.append(sampled)
    columns = ["timestamp", "price", "age_seconds", "session_id", "carried", "log_return"]
    if config.volume_kind == "interval":
        columns.append("volume")
    sampled = pd.concat(chunks, ignore_index=True)[columns] if chunks else pd.DataFrame(columns=columns)
    meta = {
        "input_rows": len(frame), "sampled_points": len(sampled), "sessions": len(chunks),
        "duplicate_rows_last_wins": duplicates,
        "missing_prices": int(sampled["price"].isna().sum()),
        "carried_prices": int(sampled["carried"].sum()),
        "valid_returns": int(sampled["log_return"].notna().sum()),
        "start": str(frame["timestamp"].min()), "end": str(frame["timestamp"].max()),
    }
    return sampled, meta
