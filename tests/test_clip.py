import os
from pathlib import Path
import pytest
from services.clip_service import ClipService
from models.match import MatchInfo, Round


@pytest.fixture
def sample_match_for_clip():
    """构造一个预置回合的Match，不绑定真实视频文件"""
    return MatchInfo(
        team_a_name="主队",
        team_b_name="客队",
        video_path="/fake/test.mp4",
        rounds=[
            Round(round_id=1, serve_ts=10.0, end_ts=15.0, winner="A", score_a=1, score_b=0),
            Round(round_id=2, serve_ts=20.0, end_ts=22.0, winner="B", score_a=1, score_b=1),
            # 非法回合：时长太短，render阶段过滤
            Round(round_id=3, serve_ts=30.0, end_ts=30.05, winner="A", score_a=2, score_b=1),
        ]
    )


def test_total_valid_duration(sample_match_for_clip):
    svc = ClipService(sample_match_for_clip)
    total = svc.get_total_valid_duration()
    assert abs(total - 7.0) < 0.001


def test_estimate_stream_copy(mocker, sample_match_for_clip):
    svc = ClipService(sample_match_for_clip)
    mocker.patch.object(svc, "get_source_bitrate", return_value=10_000_000)
    size = svc.estimate_file_size(stream_copy=True)
    expect = 7.0 * 10_000_000 / 8
    assert abs(size - expect) < 1


def test_estimate_encoding_mode(sample_match_for_clip):
    svc = ClipService(sample_match_for_clip)
    target_bitrate = 5_000_000
    size = svc.estimate_file_size(stream_copy=False, target_bitrate=target_bitrate)
    expect = 7.0 * 5_000_000 / 8
    assert abs(size - expect) < 1


def test_estimate_zero_duration(sample_match_for_clip):
    sample_match_for_clip.rounds.clear()
    svc = ClipService(sample_match_for_clip)
    size = svc.estimate_file_size(True)
    assert size == 0


def test_render_filter_short_segments(mocker, sample_match_for_clip):
    svc = ClipService(sample_match_for_clip)
    mocker.patch("pathlib.Path.exists", return_value=True)
    mocker.patch.object(svc, "_has_audio_stream", return_value=True)
    mock_run = mocker.patch("subprocess.run")
    mock_run.return_value.returncode = 0
    mock_run.return_value.stderr = ""

    ok, msg = svc.render("out.mp4", stream_copy=True)
    assert ok is True
    command = mock_run.call_args.args[0]
    filter_graph = command[command.index("-filter_complex") + 1]
    assert "trim=start=10.000000:end=15.000000" in filter_graph
    assert "atrim=start=20.000000:end=22.000000" in filter_graph
    assert "concat=n=2:v=1:a=1" in filter_graph
    assert "30.000000" not in filter_graph
    assert "-ss" not in command
    assert "copy" not in command


def test_render_no_valid_rounds(mocker):
    empty_match = MatchInfo(team_a_name="A", team_b_name="B", video_path="/fake.mp4", rounds=[])
    svc = ClipService(empty_match)
    mocker.patch("pathlib.Path.exists", return_value=True)
    ok, msg = svc.render("out.mp4")
    assert ok is False
    assert "没有有效剪辑片段" in msg


def test_render_ffmpeg_fail(mocker, sample_match_for_clip):
    svc = ClipService(sample_match_for_clip)
    mocker.patch("pathlib.Path.exists", return_value=True)
    mocker.patch.object(svc, "_has_audio_stream", return_value=False)
    mock_run = mocker.patch("subprocess.run")
    mock_run.return_value.returncode = 1
    mock_run.return_value.stderr = "ffmpeg error"

    ok, msg = svc.render("out.mp4")
    assert ok is False
    assert "ffmpeg error" in msg
    assert "剪辑失败" in msg


def test_render_source_not_exist():
    # 不mock Path.exists，自然触发文件不存在分支
    bad_match = MatchInfo(team_a_name="A", team_b_name="B", video_path="/fake/notexist.mp4", rounds=[])
    svc = ClipService(bad_match)
    ok, msg = svc.render("out.mp4")
    assert ok is False
    assert "源视频不存在" in msg


# # ========== 集成测试（真实ffmpeg，本地手动跑，需要自备小视频 test_clip_src.mp4） ==========
# @pytest.mark.integration
# @pytest.mark.skipif(not os.path.exists("test_clip_src.mp4"), reason="缺少测试样片 test_clip_src.mp4")
# def test_integration_real_ffmpeg():
#     m = MatchInfo(
#         team_a_name="A",
#         team_b_name="B",
#         video_path="test_clip_src.mp4",
#         rounds=[
#             Round(round_id=1, serve_ts=2.0, end_ts=5.0, winner="A", score_a=1, score_b=0)
#         ]
#     )
#     svc = ClipService(m)
#     out_path = "test_out.mp4"
#     ok, msg = svc.render(out_path, stream_copy=False)
#     assert ok is True
#     assert Path(out_path).exists()
#     Path(out_path).unlink()
