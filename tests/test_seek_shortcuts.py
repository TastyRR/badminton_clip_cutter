import os
import time
from unittest.mock import Mock, call, patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from models.match import MatchInfo
from ui.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    window = MainWindow()
    window.match = MatchInfo(team_a_name="A", team_b_name="B", video_path="test.mp4")
    window.video_total_sec = 60.0
    yield window
    window.key_hold_timer.stop()
    window.close()


def key_event(event_type, key, auto_repeat=False):
    return QKeyEvent(event_type, key, Qt.NoModifier, "", auto_repeat, 1)


@pytest.mark.parametrize(("key", "step"), [(Qt.Key_Left, -2.0), (Qt.Key_Right, 0.5)])
def test_short_press_seeks_once(window, key, step):
    with patch.object(window, "seek_by_second") as seek:
        window.keyPressEvent(key_event(QEvent.KeyPress, key))
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, key))
        window.on_key_hold_tick()
    seek.assert_called_once_with(step)
    assert not window.key_hold_timer.isActive()


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (Qt.Key_Left, [-2.0] * 12),
        (Qt.Key_Right, [0.5, 0.5, 0.5, 0.5, 1, 1, 1, 2, 8, 8, 16, 16]),
    ],
)
def test_hold_seeks_every_half_second_with_expected_acceleration(window, key, expected):
    with patch.object(window, "seek_by_second") as seek:
        window.keyPressEvent(key_event(QEvent.KeyPress, key))
        assert window.key_hold_timer.interval() == 500
        for elapsed in (0.5, 1, 1.5, 2, 2.5, 3.5, 4, 8, 9.5, 10, 12):
            window.hold_start_time = time.monotonic() - elapsed
            window.on_key_hold_tick()
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, key))
    assert seek.call_args_list == [call(step) for step in expected]


def test_auto_repeat_does_not_restart_or_stop_hold(window):
    with patch.object(window, "seek_by_second") as seek:
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Right))
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, Qt.Key_Right, auto_repeat=True))
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Right, auto_repeat=True))
        assert window.key_hold_timer.isActive()
        window.hold_start_time = time.monotonic() - 2
        window.on_key_hold_tick()
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, Qt.Key_Right))
        window.on_key_hold_tick()
    assert seek.call_args_list == [call(0.5), call(1.0)]


def test_shortcuts_work_when_timeline_has_focus(window):
    with patch.object(window, "seek_by_second") as seek:
        QApplication.sendEvent(window.slider_pos, key_event(QEvent.KeyPress, Qt.Key_Left))
        QApplication.sendEvent(window.slider_pos, key_event(QEvent.KeyRelease, Qt.Key_Left))
    seek.assert_called_once_with(-2.0)


def test_timeline_focus_loss_stops_seeking(window):
    with patch.object(window, "seek_by_second") as seek:
        QApplication.sendEvent(window.slider_pos, key_event(QEvent.KeyPress, Qt.Key_Left))
        QApplication.sendEvent(window.slider_pos, QFocusEvent(QEvent.FocusOut))
        window.on_key_hold_tick()
    seek.assert_called_once_with(-2.0)
    assert not window.key_hold_timer.isActive()


def test_releasing_old_direction_does_not_cancel_new_hold(window):
    with patch.object(window, "seek_by_second") as seek:
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Left))
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Right))
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, Qt.Key_Left))
        assert window.key_hold_timer.isActive()
        window.on_key_hold_tick()
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, Qt.Key_Right))
    assert seek.call_args_list == [call(-2.0), call(0.5), call(0.5)]


def test_focus_loss_stops_seeking(window):
    with patch.object(window, "seek_by_second") as seek:
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Left))
        window.focusOutEvent(QFocusEvent(QEvent.FocusOut))
        window.on_key_hold_tick()
    seek.assert_called_once_with(-2.0)
    assert not window.key_hold_timer.isActive()


def test_hold_timer_actually_repeats(window):
    with patch.object(window, "seek_by_second") as seek:
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Left))
        QTest.qWait(1200)
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, Qt.Key_Left))
    assert seek.call_args_list == [call(-2.0), call(-2.0), call(-2.0)]


@pytest.mark.parametrize("playing", [False, True])
def test_hold_preserves_original_playback_state(window, playing):
    player = Mock()
    player.playbackState.return_value = (
        QMediaPlayer.PlaybackState.PlayingState if playing
        else QMediaPlayer.PlaybackState.PausedState
    )
    with patch.object(window, "media_player", player), patch.object(window, "seek_by_second"):
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Right))
        if playing:
            player.pause.assert_called_once()
            player.playbackState.return_value = QMediaPlayer.PlaybackState.PausedState
        else:
            player.pause.assert_not_called()
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, Qt.Key_Right))
    assert player.play.call_count == int(playing)
    player.setPlaybackRate.assert_not_called()


def test_switching_video_does_not_resume_previous_playback(window):
    player = Mock()
    player.playbackState.return_value = QMediaPlayer.PlaybackState.PlayingState
    with patch.object(window, "media_player", player), patch.object(window, "seek_by_second"):
        window.keyPressEvent(key_event(QEvent.KeyPress, Qt.Key_Left))
        window.load_video_source("other.mp4")
        window.keyReleaseEvent(key_event(QEvent.KeyRelease, Qt.Key_Left))
    player.play.assert_not_called()
    assert not window.key_hold_timer.isActive()


@pytest.mark.parametrize(
    ("position", "delta", "expected"),
    [(1.0, -2.0, 0), (59.8, 0.5, 60000), (30.0, -2.0, 28000)],
)
def test_seeks_stay_within_video(window, position, delta, expected):
    with patch.object(window, "get_current_play_second", return_value=position):
        with patch.object(window.media_player, "setPosition") as set_position:
            window.seek_by_second(delta)
    set_position.assert_called_once_with(expected)
