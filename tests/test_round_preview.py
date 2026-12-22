from models.match import MatchInfo, Round
from services.round_preview import (
    format_mmss,
    create_single_round_match,
    get_preview_scores,
)


def test_format_mmss():
    assert format_mmss(0) == "00:00"
    assert format_mmss(65_000) == "01:05"


def test_create_single_round_match():
    round_info = Round(
        round_id=3,
        serve_ts=12.0,
        end_ts=20.0,
        winner="A",
        score_a=2,
        score_b=1,
    )
    match = MatchInfo(
        team_a_name="A队",
        team_b_name="B队",
        video_path="/fake/video.mp4",
        rounds=[
            round_info,
            Round(
                round_id=4,
                serve_ts=21.0,
                end_ts=28.0,
                winner="B",
                score_a=2,
                score_b=2,
            ),
        ],
    )

    preview_match = create_single_round_match(match, round_info)

    assert preview_match is not match
    assert preview_match.rounds == [round_info]
    assert preview_match.team_a_name == "A队"
    assert preview_match.video_path == "/fake/video.mp4"


def test_get_preview_scores():
    round_info = Round(
        round_id=3,
        serve_ts=12.0,
        end_ts=20.0,
        winner="A",
        score_a=2,
        score_b=1,
    )

    assert get_preview_scores(round_info, False) == (1, 1)
    assert get_preview_scores(round_info, True) == (2, 1)
