from pathlib import Path
from types import SimpleNamespace

import pytest

from ui.export_thread import ExportThread


class FakeClipService:
    def __init__(self, source, success=True):
        self.src_video = source
        self.success = success
        self.render_paths = []

    def get_total_valid_duration(self):
        return 2

    def render_with_progress(self, output, *args, **kwargs):
        self.render_paths.append(Path(output))
        Path(output).write_bytes(b"rendered")
        return self.success, "rendered" if self.success else "render failed"


def run_export(service, output, enabled=False):
    worker = ExportThread(
        service, None, SimpleNamespace(quality="高", enabled=enabled),
        str(output), "A", "B",
    )
    results = []
    worker.finished_signal.connect(lambda ok, message: results.append((ok, message)))
    worker.run()
    return results[0]


@pytest.mark.parametrize("enabled", [False, True])
def test_failed_export_preserves_existing_files(tmp_path, enabled):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "demo.mp4"
    output.write_bytes(b"existing output")
    unrelated = tmp_path / "__clean_demo.mp4"
    unrelated.write_bytes(b"existing unrelated file")
    service = FakeClipService(source, success=False)

    ok, _ = run_export(service, output, enabled)

    assert not ok
    assert output.read_bytes() == b"existing output"
    assert unrelated.read_bytes() == b"existing unrelated file"
    assert all(not path.exists() for path in service.render_paths)


@pytest.mark.parametrize("enabled", [False, True])
def test_successful_export_replaces_only_destination(tmp_path, mocker, enabled):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "demo.mp4"
    output.write_bytes(b"old")
    unrelated = tmp_path / "__clean_demo.mp4"
    unrelated.write_bytes(b"keep")
    service = FakeClipService(source)
    if enabled:
        mocker.patch("ui.export_thread.probe_size", return_value=(640, 360))

        def overlay(**kwargs):
            assert Path(kwargs["clean_video"]).read_bytes() == b"rendered"
            Path(kwargs["out_video"]).write_bytes(b"overlay")
            return True, "done"

        mocker.patch("ui.export_thread.burn_overlay_video", side_effect=overlay)

    ok, _ = run_export(service, output, enabled)

    assert ok
    assert output.read_bytes() == (b"overlay" if enabled else b"rendered")
    assert source.read_bytes() == b"source"
    assert unrelated.read_bytes() == b"keep"
    assert all(not path.exists() for path in service.render_paths)


@pytest.mark.parametrize("enabled", [False, True])
def test_export_cannot_overwrite_source(tmp_path, enabled):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    service = FakeClipService(source)

    ok, _ = run_export(service, source, enabled)

    assert not ok
    assert source.read_bytes() == b"source"
    assert not service.render_paths


def test_export_cannot_overwrite_hard_link_to_source(tmp_path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "linked.mp4"
    output.hardlink_to(source)
    service = FakeClipService(source)

    ok, _ = run_export(service, output)

    assert not ok
    assert source.read_bytes() == b"source"
    assert not service.render_paths


def test_failed_overlay_preserves_destination_and_cleans_temp(tmp_path, mocker):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "demo.mp4"
    output.write_bytes(b"existing output")
    service = FakeClipService(source)
    mocker.patch("ui.export_thread.probe_size", return_value=(640, 360))

    def failed_overlay(**kwargs):
        Path(kwargs["out_video"]).write_bytes(b"partial output")
        return False, "overlay failed"

    mocker.patch("ui.export_thread.burn_overlay_video", side_effect=failed_overlay)
    ok, message = run_export(service, output, enabled=True)

    assert not ok
    assert "overlay failed" in message
    assert output.read_bytes() == b"existing output"
    assert all(not path.exists() for path in service.render_paths)


def test_replace_failure_preserves_destination_and_reports_error(tmp_path, mocker):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    output = tmp_path / "demo.mp4"
    output.write_bytes(b"existing output")
    service = FakeClipService(source)
    mocker.patch("ui.export_thread.os.replace", side_effect=PermissionError("access denied"))

    ok, message = run_export(service, output)

    assert not ok
    assert "access denied" in message
    assert output.read_bytes() == b"existing output"
    assert all(not path.exists() for path in service.render_paths)
