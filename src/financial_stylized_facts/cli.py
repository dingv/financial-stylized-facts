"""Command-line entry point."""
import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .data import AnalysisConfig
from .report import analyze_csv
from .adapters import daily_csv, fred_csv, ebs_tick_csv, write_prepared


def main(argv=None):
    import logging
    logging.getLogger("financial_stylized_facts").setLevel(logging.INFO)
    logging.basicConfig(format="%(message)s")
    parser = argparse.ArgumentParser(description="Evaluate financial stylized facts by asset and path")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Validate synthetic series; see examples/run_reports.py for market data")
    demo.add_argument("--output",type=Path,required=True,help="New directory for inputs and report/index.html")
    demo.add_argument("--kind",choices=["basic","activity"],default="basic")
    demo.add_argument("--seed",type=int,default=20261102)
    demo.add_argument("--observations",type=int,default=2400,help="Returns per path (512–10000); activity requires an even number")
    prepare = commands.add_parser("prepare", help="Convert FRED, EBS tick or explicitly mapped daily CSV data")
    prepare.add_argument("format", choices=["fred", "ebs-tick", "daily-csv"])
    prepare.add_argument("input", type=Path)
    prepare.add_argument("--output", type=Path, required=True, help="New directory for canonical data and provenance")
    prepare.add_argument("--asset", required=True, help="FRED series, EBS currency pair or asset identifier")
    prepare.add_argument("--start")
    prepare.add_argument("--end")
    prepare.add_argument("--missing-policy", choices=["preserve", "available"], default="preserve")
    prepare.add_argument("--frequency", default="5min")
    prepare.add_argument("--max-staleness", default="5min")
    prepare.add_argument("--date-column", default="Date")
    prepare.add_argument("--price-column", default="Adj Close")
    prepare.add_argument("--price-type", help="Describe the price field explicitly for daily CSV data")
    prepare.add_argument("--volume-column")
    prepare.add_argument("--volume-unit")
    prepared = commands.add_parser("analyze-prepared", help="Analyze a prepared dataset with its saved configuration")
    prepared.add_argument("input", type=Path, help="Directory containing prices.csv and provenance.json")
    prepared.add_argument("--output", type=Path, required=True)
    prepared.add_argument("--title", default="金融市场 · 真实数据诊断")
    analyze = commands.add_parser("analyze", help="Analyze a canonical price CSV")
    analyze.add_argument("input", type=Path)
    analyze.add_argument("--output", type=Path, required=True)
    analyze.add_argument("--frequency", default="5min")
    analyze.add_argument("--timezone")
    analyze.add_argument("--max-staleness", default="0s", help="Maximum age of a carried price; the default requires exact endpoints")
    analyze.add_argument("--sampling", choices=["grid", "observations"], default="grid")
    analyze.add_argument("--observation-unit", help="Required in observations mode, e.g. trading-day")
    analyze.add_argument("--session-policy", choices=["date", "continuous"], default="date")
    analyze.add_argument("--max-lag", type=int, default=30)
    analyze.add_argument("--sf1-lag-range", type=lambda s: s if s == "auto" else tuple(map(int, s.split(":"))),
                         default=AnalysisConfig.sf1_lag_range, metavar="auto|START:END",
                         help="Inclusive lag range for mean absolute ACF")
    analyze.add_argument("--sf1-weak-threshold", type=float, default=AnalysisConfig.sf1_weak_threshold,
                         help="Inclusive upper bound of the weak MAACF category")
    analyze.add_argument("--sf1-clear-threshold", type=float, default=AnalysisConfig.sf1_clear_threshold,
                         help="Inclusive upper bound of the intermediate MAACF category")
    analyze.add_argument("--min-pairs", type=int, default=20)
    analyze.add_argument("--max-grid-points", type=int, default=2_000_000)
    analyze.add_argument("--price-type", default="unspecified")
    analyze.add_argument("--allow-missing-prices", action="store_true", help="Retain missing prices and gaps; invalid or nonpositive prices remain errors")
    analyze.add_argument("--aggregation-factors", type=int, nargs="+", default=[1, 2, 3, 5, 10, 15, 20, 30, 40, 60], help="Nonoverlapping aggregation factors in base observations")
    analyze.add_argument("--rms-window", type=int, default=20, help="Rolling RMS window in observations")
    analyze.add_argument("--burst-threshold", type=float, default=3.0, help="Burst threshold in standard deviations from the path mean")
    analyze.add_argument("--volatility-max-lag", type=int, default=100, help="Maximum lag for long-range volatility dependence")
    analyze.add_argument("--stability-blocks", type=int, default=4, help="Number of chronological stability blocks")
    analyze.add_argument("--volume-kind", choices=["none", "interval"], default="none", help="Interval volume must already refer to the base sampling interval")
    analyze.add_argument("--volume-unit", help="Unit of volume or turnover, e.g. shares, EUR or trades")
    analyze.add_argument("--coarse-factor", type=lambda s: s if s == "auto" else int(s),
                         default=AnalysisConfig.coarse_factor, metavar="auto|N",
                         help="Base observations per coarse block (auto uses sampling metadata)")
    analyze.add_argument("--conditional-model", choices=["auto", "off", "garch", "seasonality", "both"],
                         default="auto", help="SF7: default GARCH, descriptive seasonality or parallel comparison")
    analyze.add_argument("--seasonality-day-start", default="00:00", help="Local trading day boundary HH:MM")
    analyze.add_argument("--conditional-mean", choices=["constant", "ar1", "auto"], default="constant",
                         help="GARCH mean model: constant, AR(1), or same-sample BIC selection")
    analyze.add_argument("--garch-min-points", type=int, default=500)
    analyze.add_argument("--garch-max-points", type=int, help="Optional total fitted observations per path; segments are never truncated")
    analyze.add_argument("--garch-max-segments", type=int, help="Optional limit on attempted GARCH segments per path")
    analyze.add_argument("--garch-max-iter", type=int, default=500)
    analyze.add_argument("--garch-burn", type=int, default=50, help="Initial observations omitted from residual evaluation")
    analyze.add_argument("--ci-method", choices=["auto","hac","mbb","cbb"], default="auto")
    analyze.add_argument("--ci-sensitivity", action="store_true", help="Include supplementary HAC bandwidth sensitivity estimates")
    analyze.add_argument("--confidence-level", type=float, default=.95)
    analyze.add_argument("--bootstrap-samples", type=int)
    analyze.add_argument("--block-length", type=lambda s: s if s=="cube_root" else int(s))
    analyze.add_argument("--hac-bandwidth", type=lambda s: s if s=="auto" else int(s), default="auto")
    analyze.add_argument("--lag-adjustment", choices=["holm","bonferroni"], default="holm")
    analyze.add_argument("--bootstrap-reps", type=int, default=399, help="Block replicates; zero disables bootstrap intervals")
    analyze.add_argument("--bootstrap-block-lengths", type=int, nargs="+", default=[10, 20, 40], help="Block lengths for sensitivity analysis in observations")
    analyze.add_argument("--bootstrap-min-coverage", type=float, default=AnalysisConfig.bootstrap_min_coverage,
                         help="Minimum fraction of valid returns retained for SF2, SF3 and SF4 intervals (default 0.95)")
    analyze.add_argument("--bootstrap-seed", type=int, default=20261103)
    analyze.add_argument("--bootstrap-max-work", type=int, help="Optional work limit for block resampling")
    analyze.add_argument("--dependence-inference", choices=["hac", "off"], default="hac", help="Enable temporal inference; select its method with --ci-method")
    analyze.add_argument("--inference-max-lag", type=int, default=10, help="Maximum early lag for dependence inference")
    analyze.add_argument("--inference-min-pairs", type=int, default=200)
    analyze.add_argument("--hac-bandwidths", type=int, nargs="+", default=[10,20,40], help="Bartlett bandwidths for sensitivity analysis")
    analyze.add_argument("--inference-max-work", type=int)
    analyze.add_argument("--first-passage", choices=["on","off"], default="on")
    analyze.add_argument("--first-passage-horizon", type=int, default=20)
    analyze.add_argument("--first-passage-thresholds", type=float, nargs="+", default=[1.,2.,3.])
    analyze.add_argument("--first-passage-unit", choices=["sigma","log_return"], default="sigma")
    analyze.add_argument("--first-passage-min-starts", type=int, default=20)
    analyze.add_argument("--first-passage-max-work", type=int)
    analyze.add_argument("--long-memory", choices=["on","off"], default="on")
    analyze.add_argument("--long-memory-bandwidths", type=int, nargs="+", default=[0,10,20,40], help="Bandwidths for modified R/S; zero gives the independent-series reference")
    analyze.add_argument("--long-memory-min-points", type=int, default=512)
    analyze.add_argument("--long-memory-max-windows", type=int)
    analyze.add_argument("--long-memory-max-work", type=int)
    analyze.add_argument("--intermittency-windows", type=int, nargs="+", default=list(AnalysisConfig.intermittency_windows))
    analyze.add_argument("--intermittency-quantile", type=lambda s: s if s == "auto" else float(s),
                         default=AnalysisConfig.intermittency_quantile, metavar="auto|Q",
                         help="Auto checks 99%%, 97.5%% and 95%% by event count; a number fixes the quantile")
    analyze.add_argument("--permutation-reps", type=int, default=999)
    analyze.add_argument("--permutation-max-work", type=int)
    analyze.add_argument("--decay-bootstrap-reps", type=int, default=1000)
    analyze.add_argument("--decay-bootstrap-max-work", type=int)
    analyze.add_argument("--conditional-bootstrap-reps", type=int, default=199)
    analyze.add_argument("--conditional-bootstrap-max-work", type=int)
    analyze.add_argument("--title", default="金融市场 · 统计评估报告")
    for command in (demo, prepared, analyze):
        command.add_argument("--lang", choices=("zh","en"), default="zh", help="Report language (default: zh)")
    for command in (prepared, analyze):
        command.add_argument("--pdf", action="store_true", help="Also render a downloadable PDF with Chrome")
    export = commands.add_parser("export", help="Render saved results and figures without re-running analysis")
    export.add_argument("report", type=Path, help="Existing report directory with results.json and figures")
    export.add_argument("--lang", choices=("zh", "en", "both"), default="both")
    export.add_argument("--pdf", action="store_true", help="Also render downloadable PDFs with Chrome")
    args = parser.parse_args(argv)
    try:
        if args.command == "export":
            from .report_view import write_report
            archived = json.loads((args.report / "results.json").read_text(encoding="utf-8"))
            languages = ("zh", "en") if args.lang == "both" else (args.lang,)
            for lang in languages:
                alternate = f"index.{'en' if lang == 'zh' else 'zh'}.html" if len(languages) == 2 else None
                path = write_report(archived, args.report, lang=lang, filename=f"index.{lang}.html",
                                    pdf=args.pdf, alternate=alternate)
                print(path.resolve())
            return 0
        if args.command == "demo":
            from .demo import run_demo
            result=run_demo(args.output,args.kind,args.seed,args.observations,lang=args.lang)
            print(f"演示报告：{(args.output/'report/index.html').resolve()}")
            print(f"合成输入和种子已保存；分别分析 {len(result['groups'])} 条路径。HTML 可单独复制到本地打开。")
            return 0
        if args.command == "prepare":
            common = {"start": args.start, "end": args.end}
            if args.format == "fred":
                frame, config, info = fred_csv(args.input, series=args.asset, missing_policy=args.missing_policy, **common)
            elif args.format == "ebs-tick":
                frame, config, info = ebs_tick_csv(args.input, pair=args.asset, frequency=args.frequency, max_staleness=args.max_staleness, **common)
            else:
                frame, config, info = daily_csv(args.input, asset=args.asset, date_column=args.date_column, price_column=args.price_column,
                                                price_type=args.price_type, volume_column=args.volume_column, volume_unit=args.volume_unit,
                                                missing_policy=args.missing_policy, **common)
            write_prepared(frame, config, info, source=args.input, output=args.output)
            print(f"已转换 {len(frame)} 行：{args.output.resolve()}；原始文件保持不变。")
            return 0
        if args.command == "analyze-prepared":
            manifest = json.loads((args.input/"provenance.json").read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or not isinstance(manifest.get("analysis_config"), dict):
                raise ValueError("转换清单缺少 analysis_config")
            try:
                config = AnalysisConfig(**manifest["analysis_config"])
            except TypeError as exc:
                raise ValueError("转换清单包含不支持的配置字段") from exc
            result = analyze_csv(args.input/"prices.csv", args.output, config, title=args.title,lang=args.lang, source_provenance=manifest, pdf=args.pdf)
        else:
            kwargs = {k: getattr(args, k) for k in AnalysisConfig.__dataclass_fields__}
            result = analyze_csv(args.input, args.output, AnalysisConfig(**kwargs), title=args.title,lang=args.lang, pdf=args.pdf)
    except (ValueError, OSError) as exc:
        print(f"无法生成报告：{exc}", file=sys.stderr)
        return 2
    print(f"报告：{(args.output / 'index.html').resolve()}")
    print(f"分别分析 {len(result['groups'])} 组资产/路径；数值已写入 results.json 和同目录各项 CSV。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
