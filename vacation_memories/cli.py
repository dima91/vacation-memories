"""Command line: global options, start-up (private files, workdir, logging), the pipeline and the subcommands.

Without a subcommand the pipeline runs (see `pipeline`); `doctor`, `bench`, `evaluate` and `serve` (the editor)
are subcommands.
"""

import argparse
import logging
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from vacation_memories import __version__
from vacation_memories.ai.bench import DEFAULT_IMAGE_COUNT, run_bench_vision
from vacation_memories.core import exit_codes
from vacation_memories.core.config import ConfigError, Settings, ollama_url_is_local, resolve_settings
from vacation_memories.core.doctor import format_report, has_blocking_failures, run_doctor
from vacation_memories.core.logging_setup import setup_logging
from vacation_memories.core.process import ShutdownController
from vacation_memories.core.runtime_profile import DetectionEnv, detect_profile, write_runtime_profile
from vacation_memories.core.workdir import prepare_workdir
from vacation_memories.editor.server import DEFAULT_ALLOWED_HOSTS, EditorApp, serve
from vacation_memories.evaluate.prepare import (
    DEFAULT_VARIANTS,
    FULL,
    VARIANTS,
    PrepareRequest,
    parse_variants,
    run_prepare,
)
from vacation_memories.evaluate.report import ReportRequest, run_report
from vacation_memories.evaluate.synthetic import DEFAULT_SEEDS, SyntheticRequest, run_synthetic
from vacation_memories.pipeline import ANALYZE_ONLY, DRY_RUN, FULL, RENDER_ONLY, RunRequest, run_pipeline
from vacation_memories.planning.video_format import FormatError, parse_duration

logger = logging.getLogger(__name__)

ALLOWED_HOSTS_ENV = "VACATION_MEMORIES_EDITOR_HOSTS"  # comma-separated, used when --allowed-host is not given


def _common_options() -> argparse.ArgumentParser:
    """Options valid before and after the subcommand. Only the ones given appear in the namespace,
    so the layers of the configuration (CLI, environment, file, defaults) stay distinguishable."""
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    unset = argparse.SUPPRESS
    parser.add_argument("--config", type=Path, default=unset, help="TOML configuration file")
    parser.add_argument("--input", type=Path, default=unset, help="folder with the photos and clips")
    parser.add_argument("--workdir", type=Path, default=unset, help="working folder (default ./work)")
    parser.add_argument("--log-file", type=Path, default=unset, help="log file (default <workdir>/run.log)")
    parser.add_argument("--log-format", default=unset, help="text or json")
    parser.add_argument("--quiet", action="store_const", const=True, default=unset, help="only warnings on the console")
    parser.add_argument("--nice", default=unset, help="lower the priority of the process and its children (0-19)")
    parser.add_argument("--assume-tz", default=unset, help="time zone for files without a date and for Android clips, e.g. Europe/Rome")
    parser.add_argument("--jobs", default=unset, help="parallel processes: auto or a number")
    parser.add_argument("--hwaccel", default=unset, help="auto, none or an accelerator name")
    parser.add_argument("--ollama-url", default=unset, help="Ollama server URL")
    parser.add_argument("--model", default=unset, help="vision model served by Ollama")
    parser.add_argument("--ai-frames", default=unset, help="analyze exactly this many photos and clip segments with the vision model")
    parser.add_argument("--ai-samples-per-segment", default=unset,
                        help="frames of each part of a clip the vision model sees (default 1)")
    parser.add_argument("--ai-time-budget", default=unset, help="seconds the AI analysis may take (not with --ai-frames)")
    parser.add_argument("--ai-timeout", default=unset, help="seconds the vision model may take for one frame (default 120)")
    parser.add_argument("--allow-remote-ollama", action="store_const", const=True, default=unset)
    parser.add_argument("--require-ai", action="store_const", const=True, default=unset)
    parser.add_argument("--no-ai", action="store_const", const=True, default=unset)
    parser.add_argument("--no-audio-analysis", action="store_const", const=True, default=unset,
                        help="do not analyze the sound of the clips")
    return parser


def _pipeline_options(parser: argparse.ArgumentParser) -> None:
    unset = argparse.SUPPRESS
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument("--music", type=Path, default=unset, help="background music file")
    parser.add_argument("--output", type=Path, default=unset,
                        help="video file (default memories.mp4; a relative path is inside the workdir)")
    parser.add_argument("--duration", default=unset, help="length of the video: 300, 90s, 5m, 1m30s, 05:00 (default 5m)")
    parser.add_argument("--aspect", default=unset, help="16:9, 9:16, 1:1 or 4:3 (default 16:9)")
    parser.add_argument("--resolution", default=unset, help="480p, 720p, 1080p, 1440p, 4k or WxH (default 1080p)")
    parser.add_argument("--structure", default=unset, help="narrative (default), chronological or chronological-bookends")
    parser.add_argument("--preview", action="store_true", help="quick low-resolution render (540p, 24 fps)")
    parser.add_argument("--resume", action="store_true", help="resume the interrupted run of this workdir")
    modes = parser.add_argument_group("modes (mutually exclusive)")
    modes.add_argument("--analyze-only", action="store_true", help="analysis only, saved in the cache")
    modes.add_argument("--dry-run", action="store_true", help="analysis and plan, with estimates, no rendering")
    modes.add_argument("--render-only", action="store_true", help="render the existing edit_plan.json")


def build_parser() -> argparse.ArgumentParser:
    common = _common_options()
    parser = argparse.ArgumentParser(prog="vacation-memories", parents=[common], allow_abbrev=False)
    _pipeline_options(parser)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("doctor", parents=[common], allow_abbrev=False, help="check the installation")
    bench = commands.add_parser("bench", parents=[common], allow_abbrev=False, help="measure the machine")
    bench_commands = bench.add_subparsers(dest="bench_command", required=True)
    vision = bench_commands.add_parser(
        "vision", parents=[common], allow_abbrev=False, help="seconds per frame of the vision model"
    )
    vision.add_argument("--images", type=Path, help="folder with photos to use instead of synthetic images")
    vision.add_argument("--count", type=int, default=DEFAULT_IMAGE_COUNT, help="number of images (default 5)")
    editor = commands.add_parser("serve", parents=[common], allow_abbrev=False,
                                 help="the interactive editor (a local web page)")
    editor.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1)")
    editor.add_argument("--port", type=int, default=8000, help="port to listen on (default 8000)")
    editor.add_argument("--allowed-host", action="append", dest="allowed_hosts", default=None, metavar="HOST:PORT",
                        help="Host header accepted by the editor; repeatable "
                             f"(default {', '.join(DEFAULT_ALLOWED_HOSTS)}, or {ALLOWED_HOSTS_ENV})")
    evaluate = commands.add_parser("evaluate", parents=[common], allow_abbrev=False, help="evaluate the edit")
    evaluate_commands = evaluate.add_subparsers(dest="evaluate_command", required=True)
    synthetic = evaluate_commands.add_parser(
        "synthetic", parents=[common], allow_abbrev=False,
        help="the full plan against random plans, on a synthetic vacation with known truth",
    )
    synthetic.add_argument("--duration", dest="evaluation_duration", default="90",
                           help="length of the planned edit (default 90 s)")
    synthetic.add_argument("--seeds", type=int, default=DEFAULT_SEEDS,
                           help=f"random plans to compare with (default {DEFAULT_SEEDS})")
    synthetic.add_argument("--dataset-seed", type=int, default=0, help="seed of the synthetic vacation (default 0)")
    prepare = evaluate_commands.add_parser(
        "prepare", parents=[common], allow_abbrev=False,
        help="previews of the variants and the review page, for a blind comparison on the vacation",
    )
    prepare.add_argument("--duration", dest="evaluation_duration", default="90",
                         help="length of every variant (default 90 s)")
    prepare.add_argument("--variants", default=",".join(DEFAULT_VARIANTS),
                         help=f"{FULL} plus any of {', '.join(VARIANTS[1:])} (default {','.join(DEFAULT_VARIANTS)})")
    prepare.add_argument("--seed", type=int, default=None,
                         help="seed of the random variant (default: drawn, and recorded for the report)")
    prepare.add_argument("--run-id", default=None, help="name of the folder in <workdir>/eval (default: date and time)")
    prepare.add_argument("--music", type=Path, default=argparse.SUPPRESS, help="background music of the previews")
    prepare.add_argument("--aspect", default=argparse.SUPPRESS, help="16:9, 9:16, 1:1 or 4:3 (default 16:9)")
    report = evaluate_commands.add_parser(
        "report", parents=[common], allow_abbrev=False,
        help="metrics, private report and anonymous summary from the ratings exported by the review page",
    )
    report.add_argument("--run-id", default=None, help="the prepared run (default: the latest one)")
    report.add_argument("--ratings", type=Path, default=None,
                        help="ratings exported by the page (default <workdir>/eval/<run-id>/ratings.json)")
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    detection_env: DetectionEnv | None = None,
) -> int:
    """Run the CLI; `environ` and `detection_env` let tests replace the process environment and the machine."""
    args = build_parser().parse_args(argv)
    environ = os.environ if environ is None else environ
    options = {key: value for key, value in vars(args).items() if key not in _COMMAND_ARGUMENTS}
    if args.command == "evaluate" and args.evaluate_command in ("synthetic", "report"):
        # Synthetic mosaics would tell a vision model nothing, and the report reads only files.
        options.pop("require_ai", None)
        options["no_ai"] = True
    if args.version:
        print(f"vacation-memories {__version__}")
        return exit_codes.OK
    if args.command is None:
        modes = [mode for mode, flag in _MODES.items() if getattr(args, flag)]
        if len(modes) > 1:
            return exit_codes.usage_error(ConfigError(
                "--analyze-only, --dry-run and --render-only are mutually exclusive, choose one"))
    return _run(args, options, environ, detection_env)


def _run(
    args: argparse.Namespace, options: dict, environ: Mapping[str, str], detection_env: DetectionEnv | None
) -> int:
    os.umask(0o077)
    _force_utf8_streams()

    try:
        settings = resolve_settings(options, environ)
    except ConfigError as error:
        return exit_codes.usage_error(error)

    workdir_error = None
    try:
        prepare_workdir(settings.workdir)
    except OSError as error:
        workdir_error = error

    log_file = settings.log_file
    console_only_reason = None
    try:
        _check_log_file(log_file)
        setup_logging(log_file, settings.log_format, settings.quiet)
    except (ConfigError, OSError) as error:
        if settings.sources["log_file"] != "default":
            return exit_codes.usage_error(error)
        # The default log file lives in the workdir: if that cannot be used, `doctor` must still
        # report it instead of failing here.
        console_only_reason = error
        setup_logging(None, settings.log_format, settings.quiet)

    if console_only_reason:
        logger.warning("logging to the console only: %s", console_only_reason)
    if workdir_error:
        logger.error("cannot use the workdir %s: %s", settings.workdir, workdir_error)
    _apply_nice(settings.nice)
    if not settings.no_ai and settings.allow_remote_ollama and not ollama_url_is_local(settings.ollama_url):
        logger.warning(
            "the Ollama URL %s is not local: the images travel in base64 over unencrypted HTTP", settings.ollama_url
        )

    if args.command == "serve" and not args.allowed_hosts:
        listed = [host.strip() for host in environ.get(ALLOWED_HOSTS_ENV, "").split(",") if host.strip()]
        args.allowed_hosts = listed or list(DEFAULT_ALLOWED_HOSTS)
    return _COMMANDS[args.command](args, settings, detection_env, record_profile=workdir_error is None)


def _detect_and_record(settings: Settings, detection_env: DetectionEnv | None, *, record_profile: bool):
    profile = detect_profile(settings, detection_env)
    if record_profile:
        target = settings.workdir / "runtime_profile.json"
        try:
            write_runtime_profile(profile, target)
        except OSError as error:
            logger.warning("cannot save %s: %s", target, error.strerror or error)
    return profile


def _doctor(
    args: argparse.Namespace, settings: Settings, detection_env: DetectionEnv | None, *, record_profile: bool
) -> int:
    profile = _detect_and_record(settings, detection_env, record_profile=record_profile)
    checks = run_doctor(settings, profile)
    for line in format_report(checks, profile):
        print(line)
    return exit_codes.REQUIREMENTS if has_blocking_failures(checks) else exit_codes.OK


def _bench(
    args: argparse.Namespace, settings: Settings, detection_env: DetectionEnv | None, *, record_profile: bool
) -> int:
    profile = _detect_and_record(settings, detection_env, record_profile=record_profile)
    try:
        return run_bench_vision(settings, profile, detection_env, images=args.images, count=args.count)
    except ConfigError as error:
        return exit_codes.usage_error(error)


def _serve(
    args: argparse.Namespace, settings: Settings, detection_env: DetectionEnv | None, *, record_profile: bool
) -> int:
    if not record_profile:  # the workdir could not be prepared; the reason is in the log
        return exit_codes.usage_error(ConfigError(f"cannot use the workdir {settings.workdir}"))
    if settings.input is None or not Path(settings.input).is_dir():
        return exit_codes.usage_error(ConfigError("--input is required: the media root, a folder the editor lists"))
    with ShutdownController() as controller:
        app = EditorApp(settings, allowed_hosts=args.allowed_hosts, controller=controller)
        return serve(app, args.host, args.port, controller)


def _pipeline(
    args: argparse.Namespace, settings: Settings, detection_env: DetectionEnv | None, *, record_profile: bool
) -> int:
    if not record_profile:  # the workdir could not be prepared; the reason is in the log
        return exit_codes.usage_error(ConfigError(f"cannot use the workdir {settings.workdir}"))
    modes = [mode for mode, flag in _MODES.items() if getattr(args, flag)]
    request = RunRequest(mode=modes[0] if modes else FULL, resume=args.resume, preview=args.preview,
                         mode_given=bool(modes))
    return run_pipeline(settings, request, detection_env=detection_env)


def _evaluate(
    args: argparse.Namespace, settings: Settings, detection_env: DetectionEnv | None, *, record_profile: bool
) -> int:
    if not record_profile:  # the workdir could not be prepared; the reason is in the log
        return exit_codes.usage_error(ConfigError(f"cannot use the workdir {settings.workdir}"))
    command = args.evaluate_command
    try:
        if command == "synthetic":
            request = SyntheticRequest(duration=parse_duration(args.evaluation_duration), seeds=args.seeds,
                                       dataset_seed=args.dataset_seed)
        elif command == "prepare":
            request = PrepareRequest(duration=parse_duration(args.evaluation_duration),
                                     variants=parse_variants(args.variants), seed=args.seed, run_id=args.run_id)
        else:
            request = ReportRequest(run_id=args.run_id, ratings=args.ratings)
    except (ConfigError, FormatError) as error:
        return exit_codes.usage_error(error)
    if command == "synthetic":
        return run_synthetic(settings, request, detection_env=detection_env)
    if command == "prepare":
        return run_prepare(settings, request, detection_env=detection_env)
    return run_report(settings, request)


_COMMANDS = {"doctor": _doctor, "bench": _bench, "evaluate": _evaluate, "serve": _serve, None: _pipeline}
_MODES = {ANALYZE_ONLY: "analyze_only", DRY_RUN: "dry_run", RENDER_ONLY: "render_only"}
# Not settings: subcommands, their arguments and the per-run flags of the pipeline.
_COMMAND_ARGUMENTS = frozenset({
    "command", "bench_command", "images", "count", "version", "preview", "resume", *_MODES.values(),
    "evaluate_command", "evaluation_duration", "seeds", "dataset_seed", "variants", "seed", "run_id", "ratings",
    "host", "port", "allowed_hosts",
})


def _check_log_file(log_file: Path) -> None:
    """The folder must exist and be writable, and an existing file must be a writable regular file."""
    folder = log_file.parent
    if not folder.is_dir() or not os.access(folder, os.W_OK | os.X_OK):
        raise ConfigError(f"the folder of the log file does not exist or is not writable: {folder}")
    if log_file.exists() and (not log_file.is_file() or not os.access(log_file, os.W_OK)):
        raise ConfigError(f"the log file is not a writable file: {log_file}")


def _apply_nice(increment: int) -> None:
    if increment:
        try:
            os.nice(increment)
        except OSError as error:
            logger.warning("cannot lower the priority by %d: %s", increment, error.strerror)


def _force_utf8_streams() -> None:
    """Text I/O is UTF-8 whatever the locale (`LANG=C` included); what cannot be encoded is escaped."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass
