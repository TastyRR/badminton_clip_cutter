import os
from unittest.mock import patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionSlider

from models.match import MatchInfo, Round
from ui.main_window import MainWindow
from ui.round_preview_dialog import RoundPreviewDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=["main", "preview"])
def player_window(app, request, tmp_path):
    if request.param == "main":
        window = MainWindow()
        slider = window.slider_pos
        slider.setRange(0, 10000)
        offset = 0
    else:
        round_info = Round(round_id=1, serve_ts=2, end_ts=12, winner="A", score_a=1, score_b=0)
        match = MatchInfo(
            team_a_name="A", team_b_name="B",
            video_path=str(tmp_path / "missing.mp4"), rounds=[round_info],
        )
        window = RoundPreviewDialog(None, match, round_info, "A", "B")
        slider = window.slider
        offset = 2000
    window.show()
    app.processEvents()
    slider.setValue(1000)
    yield window, slider, offset
    window.media_player.stop()
    window.close()


@pytest.mark.parametrize("fraction", [0.0, 0.25, 0.75, 1.0])
def test_click_seeks_to_clicked_location(player_window, fraction):
    window, slider, offset = player_window
    point = QPoint(int((slider.width() - 1) * fraction), slider.height() // 2)
    with patch.object(window.media_player, "setPosition") as seek:
        QTest.mouseClick(slider, Qt.LeftButton, Qt.NoModifier, point)
    seek.assert_called()
    assert abs(seek.call_args.args[0] - offset - 10000 * fraction) <= 200


def test_player_updates_do_not_override_dragged_position(player_window):
    window, slider, offset = player_window
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    handle = slider.style().subControlRect(
        QStyle.CC_Slider, option, QStyle.SC_SliderHandle, slider,
    )
    with patch.object(window.media_player, "setPosition") as seek:
        QTest.mousePress(slider, Qt.LeftButton, Qt.NoModifier, handle.center())
        assert slider.isSliderDown()
        QTest.mouseMove(slider, QPoint(slider.width() * 3 // 4, slider.height() // 2))
        dragged = slider.value()
        assert dragged > 5000
        if offset:
            window.on_position_changed(offset + 1500)
        else:
            window.on_player_pos_changed(1500)
        assert slider.value() == dragged
        QTest.mouseRelease(slider, Qt.LeftButton, Qt.NoModifier)
    seek.assert_called()
    assert abs(seek.call_args.args[0] - offset - dragged) <= 10


def test_click_then_drag_continues_to_seek(player_window):
    window, slider, offset = player_window
    with patch.object(window.media_player, "setPosition") as seek:
        QTest.mousePress(
            slider, Qt.LeftButton, Qt.NoModifier,
            QPoint(slider.width() // 2, slider.height() // 2),
        )
        assert slider.isSliderDown()
        QTest.mouseMove(slider, QPoint(slider.width() * 3 // 4, slider.height() // 2))
        dragged = slider.value()
        QTest.mouseRelease(slider, Qt.LeftButton, Qt.NoModifier)
    assert 7000 < dragged < 8000
    assert abs(seek.call_args.args[0] - offset - dragged) <= 10


def test_player_updates_move_idle_slider_without_seeking(player_window):
    window, slider, offset = player_window
    with patch.object(window.media_player, "setPosition") as seek:
        if offset:
            window.on_position_changed(offset + 2500)
        else:
            window.on_player_pos_changed(2500)
    assert slider.value() == 2500
    seek.assert_not_called()


def test_right_click_does_not_seek(player_window):
    window, slider, _ = player_window
    with patch.object(window.media_player, "setPosition") as seek:
        QTest.mouseClick(
            slider, Qt.RightButton, Qt.NoModifier,
            QPoint(slider.width() * 3 // 4, slider.height() // 2),
        )
    seek.assert_not_called()
