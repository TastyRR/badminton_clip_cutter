from pathlib import Path
import time

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPainter, QFont, QFontMetrics, QColor, QImage
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
    QLabel,
    QCheckBox,
    QComboBox,
    QSlider,
    QPushButton,
    QProgressBar,
    QFileDialog,
)

from models.match import MatchInfo, Round
from services.clip_service import ClipService
from services.round_preview import (
    format_mmss,
    create_single_round_match,
    get_preview_scores,
)
from services.scoreboard import ScoreboardOptions
from ui.export_thread import ExportThread
from ui.video_widgets import Keep169RatioWidget, VideoPositionSlider
class RoundPreviewCanvas(QWidget):
    def __init__(self, team_a: str, team_b: str, round_info: Round, parent=None):
        super().__init__(parent)
        self.team_a = team_a[:20]
        self.team_b = team_b[:20]
        self.round_info = round_info
        self.frame = QImage()
        self.enabled = True
        self.position = "左上"
        self.scale = 1.0
        self.score_a = round_info.score_a
        self.score_b = round_info.score_b
        self.composite = QImage()
        self._last_frame_time = 0.0
        self._dirty = True
        self.setMinimumSize(320, 180)

    def set_frame(self, frame):
        now = time.monotonic()
        if now - self._last_frame_time < 1.0 / 30.0:
            return
        self._last_frame_time = now
        image = frame.toImage()
        if image is not None and not image.isNull():
            self.frame = image
            self._dirty = True
            self.update()

    def set_options(self, enabled: bool, position: str, scale: float,
                    score_a: int | None = None, score_b: int | None = None):
        self.enabled = enabled
        self.position = position
        self.scale = scale
        if score_a is not None:
            self.score_a = score_a
        if score_b is not None:
            self.score_b = score_b
        self._dirty = True
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._dirty = True
        self.update()

    def _compose_frame(self):
        if not self._dirty and not self.composite.isNull():
            return
        if self.width() <= 0 or self.height() <= 0:
            return
        self.composite = QImage(self.size(), QImage.Format.Format_ARGB32)
        self.composite.fill(QColor("#222222"))
        painter = QPainter(self.composite)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if not self.frame.isNull():
            scaled = self.frame.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
            x0 = (self.width() - scaled.width()) // 2
            y0 = (self.height() - scaled.height()) // 2
            painter.drawImage(x0, y0, scaled)
        else:
            painter.drawText(
                self.composite.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "正在加载回合...",
            )
            painter.end()
            self._dirty = False
            return

        if not self.enabled:
            painter.end()
            self._dirty = False
            return

        x0 = (self.width() - scaled.width()) // 2
        y0 = (self.height() - scaled.height()) // 2
        canvas_width = scaled.width()
        canvas_height = scaled.height()
        font_size = max(12, int(canvas_height * 0.038 * self.scale))
        font = QFont("Microsoft YaHei", font_size)
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        name_width = max(
            metrics.horizontalAdvance(self.team_a),
            metrics.horizontalAdvance(self.team_b),
        )
        score_width = metrics.horizontalAdvance("00")
        pad_outer = int(font_size * 0.45)
        pad_inner = int(font_size * 0.3)
        cell_height = max(font_size + 16, int(font_size * 1.7))
        board_width = name_width + pad_inner + score_width + pad_outer * 2
        board_height = cell_height * 2 + pad_outer * 2
        edge = int(canvas_height * 0.028)

        if self.position == "左上":
            board_x, board_y = x0 + edge, y0 + edge
        elif self.position == "右上":
            board_x, board_y = x0 + canvas_width - board_width - edge, y0 + edge
        elif self.position == "左下":
            board_x, board_y = x0 + edge, y0 + canvas_height - board_height - edge
        else:
            board_x, board_y = x0 + canvas_width - board_width - edge, y0 + canvas_height - board_height - edge

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 255))
        painter.drawRoundedRect(board_x, board_y, board_width, board_height, 4, 4)

        painter.setPen(QColor(255, 255, 255))
        name_x = board_x + pad_outer
        score_x = board_x + pad_outer + name_width + pad_inner
        painter.drawText(name_x, board_y + pad_outer, name_width, cell_height,
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         self.team_a)
        painter.drawText(score_x, board_y + pad_outer, score_width, cell_height,
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         str(self.score_a))
        painter.drawText(name_x, board_y + pad_outer + cell_height, name_width, cell_height,
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         self.team_b)
        painter.drawText(score_x, board_y + pad_outer + cell_height, score_width, cell_height,
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         str(self.score_b))
        painter.end()
        self._dirty = False

    def paintEvent(self, event):
        self._compose_frame()
        painter = QPainter(self)
        if not self.composite.isNull():
            painter.drawImage(0, 0, self.composite)
        painter.end()


class RoundPreviewDialog(QDialog):
    def __init__(self, parent, match: MatchInfo, round_info: Round, team_a: str, team_b: str):
        super().__init__(parent)
        self.setWindowTitle(f"回合 {round_info.round_id} 预览")
        self.resize(980, 640)
        self.match = match
        self.round_info = round_info
        self.team_a = team_a[:20]
        self.team_b = team_b[:20]

        self.media_player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.video_sink = QVideoSink(self)
        self.media_player.setAudioOutput(self.audio_output)
        self.media_player.setVideoSink(self.video_sink)

        self.video_canvas = RoundPreviewCanvas(self.team_a, self.team_b, round_info)
        self.video_sink.videoFrameChanged.connect(self.video_canvas.set_frame)
        self.video_container = Keep169RatioWidget(self.video_canvas)

        root = QVBoxLayout(self)
        root.addWidget(self.video_container, stretch=1)

        playback = QHBoxLayout()
        self.btn_play = QPushButton("播放")
        self.btn_play.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider = VideoPositionSlider()
        self.slider.setRange(0, max(0, int((round_info.end_ts - round_info.serve_ts) * 1000)))
        self.label_time = QLabel("00:00 / " + format_mmss(self.slider.maximum()))
        playback.addWidget(self.btn_play)
        playback.addWidget(self.slider, stretch=1)
        playback.addWidget(self.label_time)
        root.addLayout(playback)

        settings = QHBoxLayout()
        self.chk_scoreboard = QCheckBox("附加记分牌")
        self.chk_scoreboard.setChecked(True)
        settings.addWidget(self.chk_scoreboard)

        settings.addWidget(QLabel("位置"))
        self.cmb_position = QComboBox()
        self.cmb_position.addItems(["左上", "右上", "左下", "右下"])
        settings.addWidget(self.cmb_position)

        settings.addWidget(QLabel("大小"))
        self.slider_size = QSlider(Qt.Orientation.Horizontal)
        self.slider_size.setRange(60, 200)
        self.slider_size.setValue(100)
        settings.addWidget(self.slider_size)

        settings.addWidget(QLabel("质量"))
        self.cmb_quality = QComboBox()
        self.cmb_quality.addItems(["无损", "高", "中", "低"])
        self.cmb_quality.setCurrentText("高")
        settings.addWidget(self.cmb_quality)
        root.addLayout(settings)

        actions = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setVisible(False)
        self.btn_export = QPushButton("导出回合")
        self.btn_close = QPushButton("关闭")
        actions.addWidget(self.progress, stretch=1)
        actions.addWidget(self.btn_export)
        actions.addWidget(self.btn_close)
        root.addLayout(actions)

        self.export_thread = None
        self.btn_play.clicked.connect(self.toggle_playback)
        self.btn_export.clicked.connect(self.export_round)
        self.btn_close.clicked.connect(self.reject)
        self.slider.sliderMoved.connect(self.seek_relative)
        self.slider.clicked.connect(self.seek_relative)
        self.media_player.positionChanged.connect(self.on_position_changed)
        self.media_player.mediaStatusChanged.connect(self.on_media_status_changed)
        self.chk_scoreboard.toggled.connect(self.update_overlay)
        self.cmb_position.currentTextChanged.connect(self.update_overlay)
        self.slider_size.valueChanged.connect(self.update_overlay)

        self.media_player.setSource(QUrl.fromLocalFile(str(Path(match.video_path).resolve())))
        self.update_overlay()

    def resizeEvent(self, event):
        super().resizeEvent(event)

    def on_media_status_changed(self, status):
        if (status == QMediaPlayer.MediaStatus.LoadedMedia
                and self.media_player.playbackState() == QMediaPlayer.PlaybackState.StoppedState):
            self.media_player.setPosition(int(self.round_info.serve_ts * 1000))
            self.media_player.pause()

    def toggle_playback(self):
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
            self.btn_play.setText("播放")
            return
        position = self.media_player.position()
        end_ms = int(self.round_info.end_ts * 1000)
        if position < int(self.round_info.serve_ts * 1000) or position >= end_ms:
            self.media_player.setPosition(int(self.round_info.serve_ts * 1000))
        self.media_player.play()
        self.btn_play.setText("暂停")

    def seek_relative(self, relative_ms: int):
        start_ms = int(self.round_info.serve_ts * 1000)
        self.media_player.setPosition(start_ms + relative_ms)

    def on_position_changed(self, absolute_ms: int):
        start_ms = int(self.round_info.serve_ts * 1000)
        end_ms = int(self.round_info.end_ts * 1000)
        if absolute_ms >= end_ms:
            self.media_player.pause()
            self.btn_play.setText("播放")
            relative_ms = max(0, end_ms - start_ms)
            score_a, score_b = get_preview_scores(self.round_info, True)
        else:
            relative_ms = max(0, absolute_ms - start_ms)
            score_a, score_b = get_preview_scores(
                self.round_info,
                False,
            )
        if not self.slider.isSliderDown():
            self.slider.blockSignals(True)
            self.slider.setValue(relative_ms)
            self.slider.blockSignals(False)
        duration_ms = max(0, end_ms - start_ms)
        self.label_time.setText(
            f"{format_mmss(relative_ms)} / {format_mmss(duration_ms)}"
        )
        self.video_canvas.set_options(
            self.chk_scoreboard.isChecked(),
            self.cmb_position.currentText(),
            self.slider_size.value() / 100.0,
            score_a,
            score_b,
        )

    def update_overlay(self):
        end_ms = int(self.round_info.end_ts * 1000)
        ended = self.media_player.position() >= end_ms
        score_a, score_b = get_preview_scores(self.round_info, ended)
        self.video_canvas.set_options(
            self.chk_scoreboard.isChecked(),
            self.cmb_position.currentText(),
            self.slider_size.value() / 100.0,
            score_a,
            score_b,
        )

    def get_options(self) -> ScoreboardOptions:
        return ScoreboardOptions(
            enabled=self.chk_scoreboard.isChecked(),
            position=self.cmb_position.currentText(),
            scale=self.slider_size.value() / 100.0,
            opacity=100,
            quality=self.cmb_quality.currentText(),
        )

    def export_round(self):
        default_name = f"回合{self.round_info.round_id}.mp4"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出回合",
            str(Path(self.match.video_path).resolve().parent / default_name),
            "MP4 视频 (*.mp4)",
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".mp4"):
            out_path += ".mp4"

        export_match = create_single_round_match(self.match, self.round_info)
        clip_svc = ClipService(export_match)
        opts = self.get_options()
        self.btn_export.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(0)

        self.export_thread = ExportThread(
            clip_svc,
            export_match,
            opts,
            out_path,
            self.team_a,
            self.team_b,
        )
        self.export_thread.progress_signal.connect(
            lambda pct, _eta: self.progress.setValue(pct)
        )
        self.export_thread.finished_signal.connect(self.on_export_finished)
        self.export_thread.start()

    def on_export_finished(self, ok: bool, msg: str):
        self.btn_export.setEnabled(True)
        self.progress.setVisible(False)
        if ok:
            self.progress.setValue(100)
        from PySide6.QtWidgets import QMessageBox
        box = QMessageBox.information if ok else QMessageBox.warning
        box(self, "导出回合", msg)

    def closeEvent(self, event):
        self.media_player.stop()
        super().closeEvent(event)
