"""CLI entry point for ib-video."""

import click
import sys


@click.group()
@click.version_option(package_name="ib-video")
def main():
    """IB Music Contemporary Music Maker — Video Assembly Pipeline."""
    pass


@main.command()
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.option("--config", default="video.yaml", help="Config file path")
def validate(as_json, config):
    """Validate config and assets without rendering."""
    from pipeline.config_loader import load_config, ConfigError
    from pipeline.asset_registry import probe_all_assets, AssetError

    errors = []
    warnings = []

    try:
        project = load_config(config)
    except ConfigError as e:
        if as_json:
            import json
            click.echo(json.dumps({"valid": False, "errors": [str(e)], "warnings": []}))
        else:
            click.echo(f"ERROR [config]: {e}", err=True)
        sys.exit(3)

    try:
        registry = probe_all_assets(project)
    except AssetError as e:
        errors.extend(e.errors)

    # Timing validation
    from pipeline.timeline_builder import validate_timing
    timing_errors, timing_warnings = validate_timing(project, registry if not errors else None)
    errors.extend(timing_errors)
    warnings.extend(timing_warnings)

    if as_json:
        import json
        click.echo(json.dumps({
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
        }, indent=2))
    else:
        for w in warnings:
            click.echo(f"WARNING: {w}", err=True)
        for e in errors:
            click.echo(f"ERROR: {e}", err=True)
        if errors:
            click.echo(f"\n{len(errors)} error(s), {len(warnings)} warning(s).")
        else:
            click.echo(f"All checks passed. 0 errors, {len(warnings)} warning(s).")

    sys.exit(1 if errors else 0)


@main.command()
@click.option("--config", default="video.yaml", help="Config file path")
def timing(config):
    """Show narration-driven timing report (instant, no render)."""
    from pipeline.config_loader import load_config, ConfigError
    from pipeline.asset_registry import probe_narration_durations
    from pipeline.timeline_builder import timing_report

    try:
        project = load_config(config)
    except ConfigError as e:
        click.echo(f"ERROR [config]: {e}", err=True)
        sys.exit(3)

    durations = probe_narration_durations(project)
    report = timing_report(project, durations)
    click.echo(report)


@main.command()
@click.option("--config", default="video.yaml", help="Config file path")
def plan(config):
    """Show text-based timeline preview (instant, no render)."""
    from pipeline.config_loader import load_config, ConfigError
    from pipeline.timeline_builder import text_plan

    try:
        project = load_config(config)
    except ConfigError as e:
        click.echo(f"ERROR [config]: {e}", err=True)
        sys.exit(3)

    click.echo(text_plan(project))


@main.command(name="list-assets")
@click.option("--config", default="video.yaml", help="Config file path")
def list_assets(config):
    """List all assets with usage status."""
    from pipeline.config_loader import load_config, ConfigError
    from pipeline.asset_registry import list_assets_report

    try:
        project = load_config(config)
    except ConfigError as e:
        click.echo(f"ERROR [config]: {e}", err=True)
        sys.exit(3)

    click.echo(list_assets_report(project))


@main.command()
@click.option("--config", default="video.yaml", help="Config file path")
@click.option("--section", default=None, help="Render only this section")
@click.option("--draft", is_flag=True, help="Fast 480p draft render")
@click.option("--output", default=None, help="Override output path")
@click.option("--open", "auto_open", is_flag=True, help="Open output after render")
def build(config, section, draft, output, auto_open):
    """Build the video (full render or section/draft)."""
    from pipeline.config_loader import load_config, ConfigError
    from pipeline.asset_registry import probe_all_assets, AssetError
    from pipeline.timeline_builder import build_timeline, validate_timing
    from pipeline.audio_mixer import mix_audio
    from pipeline.encoder import encode_final

    try:
        project = load_config(config)
    except ConfigError as e:
        click.echo(f"ERROR [config]: {e}", err=True)
        sys.exit(3)

    try:
        registry = probe_all_assets(project)
    except AssetError as e:
        for err in e.errors:
            click.echo(f"ERROR: {err}", err=True)
        sys.exit(1)

    # Validate timing before rendering (skip for single-section builds)
    if not section:
        timing_errors, timing_warnings = validate_timing(project, registry)
        for w in timing_warnings:
            click.echo(f"WARNING: {w}", err=True)
        if timing_errors:
            for e in timing_errors:
                click.echo(f"ERROR: {e}", err=True)
            sys.exit(1)

    # Build
    resolution = (854, 480) if draft else tuple(project.resolution)
    out_path = output or project.output_file
    if draft and not output:
        from pathlib import Path
        p = Path(out_path)
        out_path = str(p.with_stem(p.stem + "-draft"))

    click.echo(f"Building {'draft ' if draft else ''}video...")
    timeline = build_timeline(project, registry, resolution=resolution, section_filter=section)
    audio_path = mix_audio(project, registry, timeline)
    encode_final(timeline, audio_path, out_path, resolution=resolution, draft=draft,
                 project=project, registry=registry)
    click.echo(f"Done: {out_path}")

    if auto_open:
        import subprocess
        subprocess.run(["open", out_path])
