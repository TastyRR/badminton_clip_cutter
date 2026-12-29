import json
import subprocess
from pathlib import Path

import pytest

from models.match import MatchInfo, Round
from services import clip_service, scoreboard
from services.clip_service import ClipService
from services.video_encoding import video_encoder_args
from ui.export_thread import ExportThread


@pytest.mark.parametrize("enabled", [False, True])
def test_cpu_fallback_export_with_atomic_output(tmp_path, mocker, enabled):
    bin_dir = Path(__file__).resolve().parent.parent / "bin"
    ffmpeg = bin_dir / "ffmpeg.exe"
    ffprobe = bin_dir / "ffprobe.exe"
    if not ffmpeg.exists() or not ffprobe.exists():
        pytest.skip("Project FFmpeg is unavailable")
    source = tmp_path / "source.mp4"
    subprocess.run(
        [
            str(ffmpeg), "-v", "error", "-f", "lavfi", "-i",
            "testsrc2=size=160x90:rate=10:duration=2", "-f", "lavfi", "-i",
            "sine=frequency=440:duration=2", "-c:v", "libx264", "-c:a", "aac",
            "-shortest", str(source),
        ],
        check=True,
    )
    match = MatchInfo(
        team_a_name="A", team_b_name="B", video_path=str(source),
        rounds=[Round(round_id=1, serve_ts=0.5, end_ts=1.5, winner="A", score_a=1, score_b=0)],
    )
    output = tmp_path / "output.mp4"
    output.write_bytes(b"old output")
    unrelated = tmp_path / "__clean_output.mp4"
    unrelated.write_bytes(b"keep")

    def force_failure(encoder, quality):
        args = video_encoder_args(encoder, quality)
        return args + ["-gpu", "999"] if encoder == "h264_nvenc" else args

    mocker.patch.object(clip_service, "video_encoder_args", side_effect=force_failure)
    mocker.patch.object(scoreboard, "video_encoder_args", side_effect=force_failure)
    worker = ExportThread(
        ClipService(match), match, scoreboard.ScoreboardOptions(enabled=enabled, opacity=100),
        str(output), "A", "B",
    )
    results = []
    worker.finished_signal.connect(lambda ok, message: results.append((ok, message)))
    worker.run()

    assert results and results[0][0], results
    data = json.loads(subprocess.run(
        [str(ffprobe), "-v", "error", "-show_entries", "format=duration:stream=codec_type",
         "-of", "json", str(output)],
        check=True, capture_output=True, text=True,
    ).stdout)
    assert abs(float(data["format"]["duration"]) - 1) < 0.1
    assert {stream["codec_type"] for stream in data["streams"]} == {"video", "audio"}
    assert unrelated.read_bytes() == b"keep"
    assert not list(tmp_path.glob(".badminton-export-*"))
