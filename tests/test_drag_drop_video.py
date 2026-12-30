import os
from unittest.mock import patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from models.match import MatchInfo, Round
from ui.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    window = MainWindow()
    window.show()
    app.processEvents()
    yield window
    window.media_player.stop()
    window.close()


def send_drag(target, urls, actions=Qt.CopyAction | Qt.MoveAction):
    mime = QMimeData()
    mime.setUrls(urls)
    enter = QDragEnterEvent(QPointF(10, 10), actions, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(target, enter)
    if not enter.isAccepted():
        return enter, None
    drop = QDropEvent(QPointF(10, 10), actions, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(target, drop)
    return enter, drop


@pytest.mark.parametrize("target_name", ["window", "video_widget", "edt_team_a", "slider_pos"])
def test_drop_single_video_opens_source_and_copies(window, tmp_path, target_name):
    video = tmp_path / "比赛.MP4"
    video.touch()
    target = window if target_name == "window" else getattr(window, target_name)
    with patch.object(window, "load_video_source") as load:
        enter, drop = send_drag(target, [QUrl.fromLocalFile(str(video))])
    assert enter.isAccepted() and drop.isAccepted()
    assert drop.dropAction() == Qt.CopyAction
    load.assert_called_once_with(str(video))
    assert window.match.video_path == str(video)
    assert window.clip_svc.match is window.match


@pytest.mark.parametrize("case", ["multiple", "remote", "folder", "invalid", "missing"])
def test_reject_invalid_drops_without_loading(window, tmp_path, case):
    video = tmp_path / "video.mp4"
    video.touch()
    invalid = tmp_path / "notes.txt"
    invalid.touch()
    urls = {
        "multiple": [QUrl.fromLocalFile(str(video)), QUrl.fromLocalFile(str(video))],
        "remote": [QUrl("https://example.com/video.mp4")],
        "folder": [QUrl.fromLocalFile(str(tmp_path))],
        "invalid": [QUrl.fromLocalFile(str(invalid))],
        "missing": [QUrl.fromLocalFile(str(tmp_path / "missing.mp4"))],
    }[case]
    with patch.object(window, "load_video_source") as load:
        enter, drop = send_drag(window, urls)
    assert not enter.isAccepted() and drop is None
    assert window.log_text.toPlainText()
    load.assert_not_called()


@pytest.mark.parametrize("answer", [QMessageBox.No, QMessageBox.Yes])
def test_drop_with_existing_marks_requires_confirmation(window, tmp_path, answer):
    video = tmp_path / "new.mov"
    video.touch()
    old_round = Round(round_id=1, serve_ts=1, end_ts=2, winner="A", score_a=1, score_b=0)
    old = MatchInfo(team_a_name="A", team_b_name="B", video_path="old.mp4", rounds=[old_round])
    window.match = old
    with patch("ui.main_window.QMessageBox.question", return_value=answer) as confirm:
        with patch.object(window, "load_video_source") as load:
            _, drop = send_drag(window, [QUrl.fromLocalFile(str(video))])
    assert drop.isAccepted()
    confirm.assert_called_once()
    if answer == QMessageBox.No:
        assert window.match is old
        load.assert_not_called()
    else:
        assert window.match.video_path == str(video)
        assert not window.match.rounds
        load.assert_called_once_with(str(video))


def test_drag_never_moves_source(window, tmp_path):
    video = tmp_path / "video.mkv"
    video.touch()
    with patch.object(window, "load_video_source") as load:
        enter, drop = send_drag(window, [QUrl.fromLocalFile(str(video))], Qt.MoveAction)
    assert not enter.isAccepted() and drop is None
    load.assert_not_called()


def test_non_file_text_drop_keeps_normal_editing(window):
    edit = window.edt_team_a
    edit.setText("")
    mime = QMimeData()
    mime.setText("Team")
    enter = QDragEnterEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(edit, enter)
    assert enter.isAccepted()
    drop = QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(edit, drop)
    assert drop.isAccepted()
    assert edit.text() == "Team"
