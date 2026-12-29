from pathlib import Path

import pytest

from models.match import MatchInfo, Round
from services import scoreboard


@pytest.mark.parametrize("fail_drawing", [False, True])
def test_scoreboard_uses_and_cleans_user_temp(tmp_path, mocker, fail_drawing):
    mocker.patch("tempfile.tempdir", str(tmp_path))
    round_info = Round(round_id=1, serve_ts=1, end_ts=3, winner="A", score_a=1, score_b=0)
    match = MatchInfo(team_a_name="A", team_b_name="B", video_path="source.mp4", rounds=[round_info])
    paths = []

    def draw(path, *args):
        paths.append(path)
        path.write_bytes(b"temporary png")
        if fail_drawing:
            raise OSError("draw failed")
        return 0, 0, 1, 1

    mocker.patch("services.scoreboard.draw_scoreboard_png", side_effect=draw)
    runner = mocker.patch(
        "services.scoreboard.run_ffmpeg_with_video_encoder_fallback",
        return_value=(True, "libx264", ""),
    )
    args = dict(
        clean_video="clean.mp4", out_video="out.mp4", match=match, total_dur=2,
        opts=scoreboard.ScoreboardOptions(), width=640, height=360,
        team_a="A", team_b="B", crf=23,
    )

    if fail_drawing:
        with pytest.raises(OSError, match="draw failed"):
            scoreboard.burn_overlay_video(**args)
        runner.assert_not_called()
    else:
        ok, _ = scoreboard.burn_overlay_video(**args)
        assert ok
        runner.assert_called_once()
    assert paths
    assert all(path.parent.parent == tmp_path for path in paths)
    assert all(not path.exists() for path in paths)
    assert not list(tmp_path.iterdir())
