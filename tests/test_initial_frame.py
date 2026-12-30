import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QEventLoop, QMimeData, QPoint, QPointF, QTimer, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeyEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionSlider

from models.match import MatchInfo, Round
from ui.main_window import MainWindow
from ui.round_preview_dialog import RoundPreviewDialog
from ui.scoreboard_dialog import ScoreboardDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def video(tmp_path):
    ffmpeg = Path(__file__).resolve().parent.parent / "bin" / "ffmpeg.exe"
    if not ffmpeg.exists():
        pytest.skip("Project FFmpeg is unavailable")
    path = tmp_path / "sample.mp4"
    subprocess.run(
        [
            str(ffmpeg), "-v", "error", "-f", "lavfi", "-i",
            "testsrc2=size=160x90:rate=10:duration=2", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", str(path),
        ],
        check=True,
    )
    return path


def wait_for_frame(sink, start):
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    frames = []

    def received(frame):
        if frame.isValid():
            frames.append(frame.startTime() / 1000)
            loop.quit()

    sink.videoFrameChanged.connect(received)
    timer.start(10000)
    start()
    if not frames:
        loop.exec()
    sink.videoFrameChanged.disconnect(received)
    assert frames, "No video frame received"
    return frames[0]


@pytest.mark.parametrize("load_json", [False, True])
def test_main_window_displays_initial_frame(app, video, tmp_path, load_json):
    window = MainWindow()
    try:
        if load_json:
            path = tmp_path / "match.json"
            MatchInfo(team_a_name="A", team_b_name="B", video_path=str(video)).save(str(path))
            load = window.on_load_json
        else:
            path = video
            load = window.on_select_video
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
            timestamp = wait_for_frame(window.video_widget.videoSink(), load)
        assert abs(timestamp) < 100
        assert window.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState
        assert window.media_player.position() == 0
    finally:
        window.media_player.stop()
        window.close()


def test_dropped_video_displays_first_frame(app, video):
    window = MainWindow()
    window.show()
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(video))])
    try:
        def drop_video():
            enter = QDragEnterEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            QApplication.sendEvent(window.video_widget, enter)
            assert enter.isAccepted()
            drop = QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            QApplication.sendEvent(window.video_widget, drop)
            assert drop.isAccepted()

        timestamp = wait_for_frame(window.video_widget.videoSink(), drop_video)
        assert abs(timestamp) < 100
        assert window.match.video_path == str(video)
        assert window.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    finally:
        window.media_player.stop()
        window.close()


def test_shortcuts_seek_loaded_video_without_changing_playback_state(app, video):
    window = MainWindow()
    try:
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(video), "")):
            wait_for_frame(window.video_widget.videoSink(), window.on_select_video)

        def send_key(event_type, key):
            event = QKeyEvent(event_type, key, Qt.NoModifier)
            if event_type == QEvent.KeyPress:
                window.keyPressEvent(event)
            else:
                window.keyReleaseEvent(event)

        send_key(QEvent.KeyPress, Qt.Key_Right)
        QTest.qWait(1200)
        send_key(QEvent.KeyRelease, Qt.Key_Right)
        assert 1400 <= window.media_player.position() <= 1600
        assert window.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState

        window.media_player.play()
        QTest.qWait(100)
        send_key(QEvent.KeyPress, Qt.Key_Left)
        assert window.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState
        assert window.media_player.position() == 0
        send_key(QEvent.KeyRelease, Qt.Key_Left)
        assert window.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
    finally:
        window.media_player.stop()
        window.close()


@pytest.mark.parametrize("source_type", ["different_same_duration", "different_duration", "same"])
def test_reloading_video_then_dragging_and_rewinding(app, tmp_path, source_type):
    ffmpeg = Path(__file__).resolve().parent.parent / "bin" / "ffmpeg.exe"
    if not ffmpeg.exists():
        pytest.skip("Project FFmpeg is unavailable")
    first = tmp_path / "first.mp4"
    second = first if source_type == "same" else tmp_path / "second.mp4"
    sources = [(first, 12)]
    if second != first:
        sources.append((second, 16 if source_type == "different_duration" else 12))
    for path, duration in sources:
        subprocess.run(
            [
                str(ffmpeg), "-v", "error", "-f", "lavfi", "-i",
                f"testsrc2=size=160x90:rate=10:duration={duration}", "-c:v", "libx264",
                "-pix_fmt", "yuv420p", str(path),
            ],
            check=True,
        )
    window = MainWindow()
    window.show()
    try:
        for path in (first, second):
            with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                wait_for_frame(window.video_widget.videoSink(), window.on_select_video)
        expected_duration = 16 if source_type == "different_duration" else 12
        assert window.media_player.duration() == expected_duration * 1000
        assert window.video_total_sec == expected_duration
        slider = window.slider_pos
        option = QStyleOptionSlider()
        slider.initStyleOption(option)
        handle = slider.style().subControlRect(
            QStyle.CC_Slider, option, QStyle.SC_SliderHandle, slider,
        )
        QTest.mousePress(slider, Qt.LeftButton, Qt.NoModifier, handle.center())
        QTest.mouseMove(slider, QPoint(slider.width() // 2, slider.height() // 2))
        QTest.mouseRelease(slider, Qt.LeftButton, Qt.NoModifier)
        before = window.media_player.position()
        assert abs(before - expected_duration * 500) <= 200
        QTest.keyClick(slider, Qt.Key_Left)
        assert abs(window.media_player.position() - (before - 2000)) < 100
    finally:
        window.media_player.stop()
        window.close()


@pytest.mark.parametrize("preview", [False, True])
@pytest.mark.parametrize("playing", [False, True])
def test_timeline_click_seeks_loaded_video(app, video, preview, playing):
    if preview:
        round_info = Round(round_id=1, serve_ts=0.2, end_ts=1.8, winner="A", score_a=1, score_b=0)
        match = MatchInfo(team_a_name="A", team_b_name="B", video_path=str(video), rounds=[round_info])
        window = RoundPreviewDialog(None, match, round_info, "A", "B")
        window.show()
        wait_for_frame(window.video_sink, lambda: None)
        slider = window.slider
        expected = 0.2 + 0.65 * 1.6
    else:
        window = MainWindow()
        window.show()
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(video), "")):
            wait_for_frame(window.video_widget.videoSink(), window.on_select_video)
        slider = window.slider_pos
        expected = 0.65 * 2
    try:
        if playing:
            window.media_player.play()
            QTest.qWait(100)
        QTest.mouseClick(
            slider, Qt.LeftButton, Qt.NoModifier,
            QPoint(slider.width() * 65 // 100, slider.height() // 2),
        )
        assert abs(window.media_player.position() / 1000 - expected) < 0.1
        state = QMediaPlayer.PlaybackState.PlayingState if playing else QMediaPlayer.PlaybackState.PausedState
        assert window.media_player.playbackState() == state
    finally:
        window.media_player.stop()
        window.close()


@pytest.mark.parametrize("playing", [False, True])
@pytest.mark.parametrize("load_json", [False, True])
def test_reloading_video_displays_new_first_frame(app, video, tmp_path, playing, load_json):
    ffmpeg = Path(__file__).resolve().parent.parent / "bin" / "ffmpeg.exe"
    second_video = tmp_path / "second.mp4"
    subprocess.run(
        [
            str(ffmpeg), "-v", "error", "-f", "lavfi", "-i",
            "color=c=red:size=160x90:rate=10:duration=2", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", str(second_video),
        ],
        check=True,
    )
    window = MainWindow()
    try:
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(video), "")):
            wait_for_frame(window.video_widget.videoSink(), window.on_select_video)
        if playing:
            window.media_player.play()
        if load_json:
            path = tmp_path / "second.json"
            MatchInfo(team_a_name="A", team_b_name="B", video_path=str(second_video)).save(str(path))
            load = window.on_load_json
        else:
            path = second_video
            load = window.on_select_video
        sink = window.video_widget.videoSink()
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        frames = []

        def received(frame):
            image = frame.toImage()
            if not image.isNull():
                color = image.pixelColor(image.width() // 2, image.height() // 2)
                if color.red() > 200 and color.green() < 30 and color.blue() < 30:
                    frames.append(frame.startTime() / 1000)
                    loop.quit()

        sink.videoFrameChanged.connect(received)
        timer.start(5000)
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
            load()
        if not frames:
            loop.exec()
        sink.videoFrameChanged.disconnect(received)
        assert frames, "New video did not display a frame"
        assert abs(frames[0]) < 100
        assert window.media_player.position() == 0
        assert window.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    finally:
        window.media_player.stop()
        window.close()


@pytest.mark.parametrize("load_json", [False, True])
def test_reloading_same_video_displays_first_frame(app, video, tmp_path, load_json):
    window = MainWindow()
    try:
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(video), "")):
            wait_for_frame(window.video_widget.videoSink(), window.on_select_video)
        wait_for_frame(window.video_widget.videoSink(), lambda: window.media_player.setPosition(1000))
        if load_json:
            path = tmp_path / "match.json"
            MatchInfo(team_a_name="A", team_b_name="B", video_path=str(video)).save(str(path))
            load = window.on_load_json
        else:
            path = video
            load = window.on_select_video
        with patch("ui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
            timestamp = wait_for_frame(window.video_widget.videoSink(), load)
        assert abs(timestamp) < 100
        assert window.media_player.position() == 0
        assert window.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    finally:
        window.media_player.stop()
        window.close()


def test_round_preview_displays_round_start(app, video):
    round_info = Round(round_id=1, serve_ts=1, end_ts=1.8, winner="A", score_a=1, score_b=0)
    match = MatchInfo(team_a_name="A", team_b_name="B", video_path=str(video), rounds=[round_info])
    dialog = RoundPreviewDialog(None, match, round_info, "A", "B")
    try:
        timestamp = wait_for_frame(dialog.video_sink, lambda: None)
        assert abs(timestamp - 1000) <= 100
        assert not dialog.video_canvas.frame.isNull()
        assert dialog.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState
        assert dialog.media_player.position() == 1000
        dialog.toggle_playback()
        assert dialog.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        dialog.toggle_playback()
        assert dialog.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState
    finally:
        dialog.media_player.stop()
        dialog.close()


def test_scoreboard_background_uses_user_temp(app, video, tmp_path, mocker):
    temp_root = tmp_path / "user-temp"
    temp_root.mkdir()
    mocker.patch("tempfile.tempdir", str(temp_root))
    match = MatchInfo(team_a_name="A", team_b_name="B", video_path=str(video))
    dialog = ScoreboardDialog(None, str(video), match, "A", "B", 2)
    try:
        dialog.load_background_frame()
        assert dialog.bg_pix is not None
        assert not dialog.bg_pix.isNull()
        assert not list(temp_root.iterdir())
    finally:
        dialog.close()


def test_scoreboard_background_failure_is_visible(app, video, mocker):
    match = MatchInfo(team_a_name="A", team_b_name="B", video_path=str(video))
    dialog = ScoreboardDialog(None, str(video), match, "A", "B", 2)
    mocker.patch(
        "ui.scoreboard_dialog.subprocess.run",
        return_value=SimpleNamespace(returncode=1, stderr="ffmpeg failed"),
    )
    try:
        dialog.load_background_frame()
        assert "ffmpeg failed" in dialog.tip.text()
    finally:
        dialog.close()


@pytest.mark.parametrize(
    "handler",
    [MainWindow.on_media_status_changed, RoundPreviewDialog.on_media_status_changed],
)
def test_loading_does_not_interrupt_requested_playback(handler):
    player = Mock()
    player.playbackState.return_value = QMediaPlayer.PlaybackState.PlayingState
    window = SimpleNamespace(
        media_player=player,
        round_info=SimpleNamespace(serve_ts=1),
        _changing_media_source=False,
        on_player_duration_changed=Mock(),
    )
    handler(window, QMediaPlayer.MediaStatus.LoadedMedia)
    player.setPosition.assert_not_called()
    player.pause.assert_not_called()
