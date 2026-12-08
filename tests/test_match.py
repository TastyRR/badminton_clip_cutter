from datetime import date
import pytest
from models.match import MatchInfo
from services.match_service import MatchService

@pytest.fixture
def sample_match():
    return MatchInfo(
        team_a_name="主队",
        team_b_name="客队",
        video_path="/test/demo.mp4"
    )

def test_add_serve_then_score_a(sample_match):
    svc = MatchService(sample_match)
    ok, msg = svc.add_mark("serve", 10.0)
    assert ok is True
    ok, msg = svc.add_mark("score_a", 15.0)
    assert ok is True
    assert sample_match.current_score_a == 1
    assert len(sample_match.rounds) == 1

def test_cannot_score_without_serve(sample_match):
    svc = MatchService(sample_match)
    ok, msg = svc.add_mark("score_a", 12.0)
    assert ok is False

def test_cannot_double_serve(sample_match):
    svc = MatchService(sample_match)
    svc.add_mark("serve", 10)
    ok, msg = svc.add_mark("serve", 12)
    assert ok is False

def test_undo_score(sample_match):
    svc = MatchService(sample_match)
    svc.add_mark("serve", 10)
    svc.add_mark("score_a", 15)
    assert sample_match.current_score_a == 1
    svc.undo_last_mark()
    assert sample_match.current_score_a == 0
    assert len(sample_match.rounds) == 0
    assert len(sample_match.marks) == 1

def test_save_load(tmp_path, sample_match):
    svc = MatchService(sample_match)
    svc.add_mark("serve", 10)
    svc.add_mark("score_a",15)
    sample_match.match_date = date(2026, 11, 29)
    f = tmp_path / "test.match.json"
    sample_match.save(str(f))
    loaded = MatchInfo.load(str(f))
    assert loaded.current_score_a == 1
    assert len(loaded.rounds) == 1
    assert loaded.match_date == date(2026, 11, 29)


def test_legacy_json_defaults_match_date(tmp_path):
    f = tmp_path / "legacy.match.json"
    f.write_text(
        '{"team_a_name":"A","team_b_name":"B","video_path":"video.mp4"}',
        encoding="utf-8",
    )

    loaded = MatchInfo.load(str(f))

    assert isinstance(loaded.match_date, date)
