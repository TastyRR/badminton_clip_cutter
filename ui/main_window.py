import re
import time
from datetime import date
from pathlib import Path
from PySide6.QtCore import QEvent, Qt, QUrl, QTimer, QDate
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QKeyEvent
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtWidgets import (
    QMainWindow, QFileDialog, QInputDialog, QDialog, QTableWidgetItem, QMessageBox, QWidget,
)
from models.match import MatchInfo, Round
from services.clip_service import ClipService
from ui.export_thread import ExportThread
from ui.main_window_layout import setup_main_window_layout
from ui.scoreboard_dialog import ScoreboardDialog
from ui.round_preview_dialog import RoundPreviewDialog
from ui.video_widgets import ClickableVideoWidget

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("羽球录像粗剪")
        self.resize(1600, 900)
        self.setMinimumSize(900, 600)
        self.match: MatchInfo | None = None
        self.clip_svc: ClipService | None = None
        self.export_thread: ExportThread | None = None
        self.render_started_at: float | None = None

        self.temp_serve_ts: float | None = None
        self.score_a: int = 0
        self.score_b: int = 0
        self.last_dead_ts = 0.0

        self.video_total_sec = 0.0
        self.key_hold_timer = QTimer(self)
        self.key_hold_timer.setInterval(500)
        self.key_hold_timer.setTimerType(Qt.PreciseTimer)
        self.key_hold_timer.timeout.connect(self.on_key_hold_tick)
        self.hold_direction = 0
        self.hold_start_time = 0.0
        self._resume_after_seek = False

        self.media_player = QMediaPlayer()
        self._changing_media_source = False
        self.audio_out = QAudioOutput()
        self.video_widget = ClickableVideoWidget()
        self.video_widget.setAspectRatioMode(Qt.KeepAspectRatio)
        self.media_player.setAudioOutput(self.audio_out)
        self.media_player.setVideoOutput(self.video_widget)
        self.video_widget.clicked.connect(self.on_play_pause)

        setup_main_window_layout(self)
        self.setAcceptDrops(True)
        for widget in self.findChildren(QWidget):
            widget.setAcceptDrops(True)
            widget.installEventFilter(self)

        self.btn_select_video.clicked.connect(self.on_select_video)
        self.btn_load_json.clicked.connect(self.on_load_json)
        self.btn_save_json.clicked.connect(self.on_save_json)
        self.btn_select_out.clicked.connect(self.on_select_out)
        self.btn_render.clicked.connect(self.on_render)
        self.btn_play.clicked.connect(self.on_play_pause)
        self.media_player.positionChanged.connect(self.on_player_pos_changed)
        self.media_player.durationChanged.connect(self.on_player_duration_changed)
        self.media_player.mediaStatusChanged.connect(self.on_media_status_changed)
        self.slider_pos.sliderMoved.connect(self.on_slider_moved)
        self.slider_pos.clicked.connect(self.on_slider_moved)

        self.btn_serve.clicked.connect(self.record_serve)
        self.btn_score_a.clicked.connect(lambda: self.create_round("A"))
        self.btn_score_b.clicked.connect(lambda: self.create_round("B"))
        self.btn_undo_last.clicked.connect(self.undo_last_round)
        self.btn_clear_all.clicked.connect(self.clear_all_marks)

        self.setFocusPolicy(Qt.StrongFocus)

    def log(self, msg: str):
        self.log_text.append(msg)

    def get_current_play_second(self) -> float:
        return self.media_player.position() / 1000.0

    def seek_by_second(self, delta_sec: float):
        if not self.match:
            return
        now = self.get_current_play_second()
        new_ts = max(0.0, min(self.video_total_sec, now + delta_sec))
        self.media_player.setPosition(int(new_ts * 1000))

    def on_key_hold_tick(self):
        if self.hold_direction == 0:
            return
        if self.hold_direction < 0:
            self.seek_by_second(-2.0)
        else:
            elapsed = time.monotonic() - self.hold_start_time
            doublings = min(5, max(0, int(elapsed // 2)))
            self.seek_by_second(0.5 * (2 ** doublings))

    def stop_key_hold(self, resume=True):
        self.key_hold_timer.stop()
        self.hold_direction = 0
        if (resume and self._resume_after_seek
                and self.media_player.playbackState() == QMediaPlayer.PlaybackState.PausedState):
            self.media_player.play()
        self._resume_after_seek = False

    def get_next_round_id(self):
        if not self.match or len(self.match.rounds) == 0:
            return 1
        return max(r.round_id for r in self.match.rounds) + 1

    def record_serve(self):
        if not self.match:
            self.log("请先加载视频! ")
            return
        ts = self.get_current_play_second()
        if ts < self.last_dead_ts:
            self.log(f"禁止: 发球时间 {ts:.3f}s 早于上一回合死球时间 {self.last_dead_ts:.3f}s")
            return
        self.temp_serve_ts = ts
        self.label_mark_status.setText(f"打点状态: 已记录发球 按1/2或点击得分按钮结束回合")
        self.log(f"记录发球 serve_ts: {ts:.3f} s")

    def create_round(self, winner: str):
        if not self.match:
            self.log("请先加载视频! ")
            return
        if self.temp_serve_ts is None:
            self.log("请先按 S / 点击[ 记录发球] 标记发球时间! ")
            return
        end_ts = self.get_current_play_second()
        serve_ts = self.temp_serve_ts
        if end_ts <= serve_ts:
            self.log(f"非法回合: 终点{end_ts:.3f}s <= 发球{serve_ts:.3f}s")
            return
        if end_ts > self.video_total_sec:
            self.log(f"非法回合: 超出视频总时长 {self.video_total_sec:.3f}s")
            return

        if winner == "A":
            self.score_a += 1
        else:
            self.score_b += 1

        rid = self.get_next_round_id()
        new_round = Round(
            round_id=rid,
            serve_ts=serve_ts,
            end_ts=end_ts,
            winner=winner,
            score_a=self.score_a,
            score_b=self.score_b
        )
        self.match.rounds.append(new_round)
        self.last_dead_ts = end_ts
        self.temp_serve_ts = None
        self.label_mark_status.setText("打点状态: 等待按S / 点击[ 记录发球] ")
        team_a = self.edt_team_a.text().strip()
        team_b = self.edt_team_b.text().strip()
        self.label_score.setText(f"当前比分 {self.score_a} : {self.score_b}")
        self.refresh_table()
        self.log(f"新增回合[{rid}]: {serve_ts:.3f} ~ {end_ts:.3f}s, winner:{winner}, 比分 {team_a}:{self.score_a} {team_b}:{self.score_b}")

    def undo_last_round(self):
        if not self.match or len(self.match.rounds) == 0:
            self.log("没有可撤销的回合! ")
            return
        removed = self.match.rounds.pop()
        if len(self.match.rounds) > 0:
            last = self.match.rounds[-1]
            self.score_a = last.score_a
            self.score_b = last.score_b
            self.last_dead_ts = last.end_ts
        else:
            self.score_a = 0
            self.score_b = 0
            self.last_dead_ts = 0.0
        self.temp_serve_ts = None
        self.label_score.setText(f"当前比分 {self.score_a} : {self.score_b}")
        self.label_mark_status.setText("打点状态: 等待按S / 点击[ 记录发球] ")
        self.refresh_table()
        self.log(f"撤销上一回合[{removed.round_id}]")

    def toggle_round_winner(self, row: int):
        if not self.match or row < 0 or row >= len(self.match.rounds):
            self.log("请先选择一个有效回合")
            return

        rounds = self.match.rounds
        round_info = rounds[row]
        old_winner = round_info.winner
        round_info.winner = "B" if old_winner == "A" else "A"

        score_a = rounds[row - 1].score_a if row > 0 else 0
        score_b = rounds[row - 1].score_b if row > 0 else 0
        for affected_round in rounds[row:]:
            if affected_round.winner == "A":
                score_a += 1
            else:
                score_b += 1
            affected_round.score_a = score_a
            affected_round.score_b = score_b

        self.score_a = rounds[-1].score_a
        self.score_b = rounds[-1].score_b
        self.label_score.setText(f"当前比分 {self.score_a} : {self.score_b}")
        self.refresh_table()
        self.table.setCurrentCell(row, 3)
        self.table.scrollToItem(self.table.item(row, 3))
        self.setFocus()
        self.log(
            f"回合[{round_info.round_id}] 得分方由 {old_winner} 改为 {round_info.winner}; "
            f"后续比分已重算, 当前比分 {self.score_a}:{self.score_b}"
        )

    def clear_all_marks(self):
        from PySide6.QtWidgets import QMessageBox
        ret = QMessageBox.question(
            self,
            "确认清空",
            "清空全部回合标记, 队名还原为默认A, B, 此操作不可撤销, 是否继续? ",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if ret != QMessageBox.Yes:
            return

        # 清空match以及clip服务
        self.match = None
        self.clip_svc = None

        # 打点状态重置
        self.temp_serve_ts = None
        self.score_a = 0
        self.score_b = 0
        self.last_dead_ts = 0.0

        # 清空表格
        self.table.setRowCount(0)

        # 队名还原默认A/B
        self.edt_team_a.setText("A")
        self.edt_team_b.setText("B")
        self.team_a = "A"
        self.team_b = "B"

        # 更新状态文字和比分标签
        self.label_mark_status.setText("打点状态: 等待按 S / 点击[ 记录发球] ")
        self.label_score.setText(f"当前比分 {self.score_a} : {self.score_b}")

        self.log("✅ 已清空全部标记, 队名还原为 A / B")

    def on_table_cell_click(self, row, col):
        if col == 0:
            self.open_round_preview(row)
            return
        if col == 3:
            self.toggle_round_winner(row)
            return
        if col not in (1, 2):
            return
        item = self.table.item(row, col)
        if not item:
            return
        try:
            t = float(item.text())
            self.media_player.setPosition(int(t * 1000))
        except ValueError:
            pass

    def open_round_preview(self, row: int):
        if not self.match or row < 0 or row >= len(self.match.rounds):
            self.log("请先选择一个有效回合")
            return
        team_a = self.edt_team_a.text().strip() or "A队"
        team_b = self.edt_team_b.text().strip() or "B队"
        round_info = self.match.rounds[row]
        dlg = RoundPreviewDialog(self, self.match, round_info, team_a, team_b)
        dlg.exec()
        self.setFocus()

    def set_round_score(self, idx: int, field: str, val: int):
        rr = self.match.rounds[idx]
        try:
            setattr(rr, field, val)
        except Exception:
            try:
                self.match.rounds[idx] = rr.model_copy(update={field: val})
            except Exception:
                self.match.rounds[idx] = rr.copy(update={field: val})

    def check_score_chain(self):
        prev_a, prev_b = 0, 0
        for i, r in enumerate(self.match.rounds):
            if i == 0:
                prev_a, prev_b = r.score_a, r.score_b
                continue
            da = r.score_a - prev_a
            db = r.score_b - prev_b
            if (da, db) == (1, 0):
                if r.winner != "A":
                    return False, f"回合[{r.round_id}]: A 加分但得分方标记为 {r.winner}"
            elif (da, db) == (0, 1):
                if r.winner != "B":
                    return False, f"回合[{r.round_id}]: B 加分但得分方标记为 {r.winner}"
            else:
                return False, (f"回合[{r.round_id}]: 比分从 {prev_a}:{prev_b} 变成 "
                               f"{r.score_a}:{r.score_b}, 单回合增量不合法")
            prev_a, prev_b = r.score_a, r.score_b
        return True, ""

    def on_table_cell_double_click(self, row, col):
        if not self.match or len(self.match.rounds) == 0:
            return
        if col not in (4, 5):
            self.log("只有 A队分数 / B队分数 两列可以修正, 双击对应单元格")
            return
        if row < 0 or row >= len(self.match.rounds):
            return

        cur_round = self.match.rounds[row]
        is_a = (col == 4)
        field = "score_a" if is_a else "score_b"
        team_name = self.edt_team_a.text().strip() if is_a else self.edt_team_b.text().strip()
        team_name = team_name or ("A队" if is_a else "B队")
        old_val = getattr(cur_round, field)

        new_val, ok = QInputDialog.getInt(
            self, "修正比分",
            f"回合 {cur_round.round_id} 的 {team_name} 分数( 当前 {old_val}) : \n"
            f"确认后, 全部 {len(self.match.rounds)} 条记录会同步平移, \n"
            f"每回合的得分增量保持不变. ",
            old_val, 0, 99, 1
        )
        if not ok:
            self.setFocus()
            return

        delta = new_val - old_val
        if delta == 0:
            self.log("分数未变化, 取消修正")
            self.setFocus()
            return

        for rr in self.match.rounds:
            if getattr(rr, field) + delta < 0:
                self.log(f"修正失败: 整体平移 {delta:+d} 后, 回合[{rr.round_id}] 的 {team_name} 分数会变成负数")
                self.setFocus()
                return

        for i, rr in enumerate(self.match.rounds):
            self.set_round_score(i, field, getattr(rr, field) + delta)

        last = self.match.rounds[-1]
        self.score_a = last.score_a
        self.score_b = last.score_b
        self.label_score.setText(f"当前比分 {self.score_a} : {self.score_b}")

        self.refresh_table()
        self.table.scrollToItem(self.table.item(row, 0))
        self.log(f"修正比分: 回合[{cur_round.round_id}] {team_name} {old_val} → {new_val}, "
                 f"全部 {len(self.match.rounds)} 条记录同步{'加' if delta > 0 else '减'} {abs(delta)} 分")

        ok_chain, msg = self.check_score_chain()
        if ok_chain:
            self.log("得分链校验通过: 每回合均为单方 +1 分")
        else:
            self.log(f"注意: 得分链存在异常 —— {msg}")
        self.setFocus()

    def eventFilter(self, watched, event):
        if (isinstance(event, (QDragEnterEvent, QDragMoveEvent, QDropEvent))
                and event.mimeData().hasUrls()):
            return self.handle_video_drop(event)
        if watched is self.slider_pos:
            if event.type() == QEvent.FocusOut:
                self.stop_key_hold()
            elif isinstance(event, QKeyEvent) and event.key() in (Qt.Key_Left, Qt.Key_Right):
                if event.type() == QEvent.KeyPress:
                    self.keyPressEvent(event)
                    return True
                if event.type() == QEvent.KeyRelease:
                    self.keyReleaseEvent(event)
                    return True
        return super().eventFilter(watched, event)

    def handle_video_drop(self, event):
        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            event.ignore()
            if event.type() == QEvent.DragEnter:
                self.log("请拖入单个本地视频文件（MP4、MKV 或 MOV）")
            return True
        path = Path(urls[0].toLocalFile())
        if not path.is_file() or path.suffix.lower() not in (".mp4", ".mkv", ".mov"):
            event.ignore()
            if event.type() == QEvent.DragEnter:
                self.log("无法载入：请拖入存在的 MP4、MKV 或 MOV 视频文件")
            return True
        if not event.possibleActions() & Qt.CopyAction:
            event.ignore()
            return True
        event.setDropAction(Qt.CopyAction)
        event.accept()
        if event.type() == QEvent.Drop:
            if self.match and (self.match.rounds or self.match.marks or self.temp_serve_ts is not None):
                answer = QMessageBox.question(
                    self, "更换源视频",
                    "载入新视频会清空当前标记，请先保存。是否继续？",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
                )
                if answer != QMessageBox.Yes:
                    return True
            self.open_source_video(str(path))
        return True

    def dragEnterEvent(self, event):
        if not event.mimeData().hasUrls():
            event.ignore()
            return
        self.handle_video_drop(event)

    def dragMoveEvent(self, event):
        self.handle_video_drop(event)

    def dropEvent(self, event):
        self.handle_video_drop(event)

    def keyPressEvent(self, event):
        key = event.key()
        if event.isAutoRepeat():
            if key in (Qt.Key_Left, Qt.Key_Right):
                event.accept()
                return
            return super().keyPressEvent(event)

        if key == Qt.Key_Space:
            self.on_play_pause()
            event.accept()
            return
        elif key == Qt.Key_1:
            self.create_round("A")
            event.accept()
            return
        elif key == Qt.Key_2:
            self.create_round("B")
            event.accept()
            return
        elif key == Qt.Key_S:
            self.record_serve()
            event.accept()
            return
        elif key == Qt.Key_R:
            self.undo_last_round()
            event.accept()
            return
        elif key == Qt.Key_T:
            if not self.match or not self.match.rounds:
                self.log("没有可修改得分方的回合")
            else:
                self.toggle_round_winner(len(self.match.rounds) - 1)
            event.accept()
            return
        elif key in (Qt.Key_Left, Qt.Key_Right):
            if not self.match:
                event.accept()
                return
            if self.hold_direction == 0:
                self._resume_after_seek = (
                    self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                )
                if self._resume_after_seek:
                    self.media_player.pause()
            self.hold_direction = -1 if key == Qt.Key_Left else 1
            self.hold_start_time = time.monotonic()
            self.seek_by_second(-2.0 if self.hold_direction < 0 else 0.5)
            self.key_hold_timer.start()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Left, Qt.Key_Right):
            if not event.isAutoRepeat():
                direction = -1 if key == Qt.Key_Left else 1
                if direction == self.hold_direction:
                    self.stop_key_hold()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.stop_key_hold()
        super().focusOutEvent(event)

    def on_select_video(self):
        fp, _ = QFileDialog.getOpenFileName(self, "选择视频", "", "视频文件 (*.mp4 *.mkv *.mov)")
        if not fp:
            return
        self.open_source_video(fp)

    def open_source_video(self, fp: str):
        self.load_video_source(fp)
        self.match = MatchInfo(
            team_a_name=self.edt_team_a.text().strip(),
            team_b_name=self.edt_team_b.text().strip(),
            video_path=fp,
            match_date=date.fromisoformat(self.edt_match_date.date().toString("yyyy-MM-dd")),
        )
        self.clip_svc = ClipService(self.match)
        self.edt_out.clear()
        self.temp_serve_ts = None
        self.score_a = 0
        self.score_b = 0
        self.last_dead_ts = 0.0
        self.label_mark_status.setText("打点状态: 等待按S / 点击[ 记录发球] ")
        self.label_score.setText(f"当前比分 {self.score_a} : {self.score_b}")
        self.log(f"已加载源视频: {fp}")
        self.refresh_table()

    def load_video_source(self, path: str):
        self.stop_key_hold(resume=False)
        self.video_total_sec = 0.0
        self._changing_media_source = True
        try:
            self.media_player.stop()
            self.media_player.setSource(QUrl.fromLocalFile(path))
        finally:
            self._changing_media_source = False
        if self.media_player.mediaStatus() == QMediaPlayer.MediaStatus.LoadedMedia:
            self.on_media_status_changed(QMediaPlayer.MediaStatus.LoadedMedia)

    def on_media_status_changed(self, status):
        if self._changing_media_source or status != QMediaPlayer.MediaStatus.LoadedMedia:
            return
        self.on_player_duration_changed(self.media_player.duration())
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.StoppedState:
            self.media_player.setPosition(0)
            self.media_player.pause()

    def on_play_pause(self):
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
        else:
            self.media_player.play()

    def on_player_pos_changed(self, pos_ms):
        if not self.slider_pos.isSliderDown():
            self.slider_pos.setValue(pos_ms)
        dur_ms = self.media_player.duration()
        self.label_time.setText(f"{self.ms2str(pos_ms)} / {self.ms2str(dur_ms)}")

    def on_player_duration_changed(self, dur_ms):
        self.slider_pos.setRange(0, dur_ms)
        self.video_total_sec = dur_ms / 1000.0

    def on_slider_moved(self, val):
        self.media_player.setPosition(val)

    @staticmethod
    def ms2str(ms: int) -> str:
        s = ms // 1000
        m = s // 60
        s = s % 60
        return f"{m:02d}:{s:02d}"

    def on_load_json(self):
        fp, _ = QFileDialog.getOpenFileName(self, "加载标记", "", "JSON (*.json)")
        if not fp:
            return
        self.match = MatchInfo.load(fp)
        self.clip_svc = ClipService(self.match)
        self.load_video_source(self.match.video_path)
        self.edt_out.clear()
        self.edt_team_a.setText(self.match.team_a_name)
        self.edt_team_b.setText(self.match.team_b_name)
        self.edt_match_date.setDate(QDate.fromString(self.match.match_date.isoformat(), "yyyy-MM-dd"))

        self.temp_serve_ts = None
        if len(self.match.rounds) > 0:
            last = self.match.rounds[-1]
            self.score_a = last.score_a
            self.score_b = last.score_b
            self.last_dead_ts = last.end_ts
        else:
            self.score_a = 0
            self.score_b = 0
            self.last_dead_ts = 0.0
        self.label_mark_status.setText("打点状态: 等待按S / 点击[ 记录发球] ")
        self.label_score.setText(f"当前比分 {self.score_a} : {self.score_b}")
        self.log(f"加载json成功, 视频路径: {self.match.video_path}")
        self.refresh_table()

    def on_save_json(self):
        if not self.match:
            self.log("请先加载视频或标记! ")
            return
        self.match.team_a_name = self.edt_team_a.text().strip()
        self.match.team_b_name = self.edt_team_b.text().strip()
        self.match.match_date = date.fromisoformat(self.edt_match_date.date().toString("yyyy-MM-dd"))
        fp, _ = QFileDialog.getSaveFileName(
            self, "保存标记", f"{self.get_default_filename_stem()}.json", "JSON (*.json)"
        )
        if not fp:
            return
        self.match.save(fp)
        self.log(f"标记已保存至 {fp}")

    def on_select_out(self):
        self.match.team_a_name = self.edt_team_a.text().strip()
        self.match.team_b_name = self.edt_team_b.text().strip()
        fp, _ = QFileDialog.getSaveFileName(
            self, "输出视频", f"{self.get_default_filename_stem()}.mp4", "MP4 (*.mp4)"
        )
        if fp:
            self.edt_out.setText(fp)

    def get_default_filename_stem(self) -> str:
        team_a = self.edt_team_a.text().strip() or "A"
        team_b = self.edt_team_b.text().strip() or "B"
        match_date = self.edt_match_date.date().toString("yyyy-MM-dd")
        return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", f"{team_a}_{team_b}_{match_date}")

    def refresh_table(self):
        self.table.setRowCount(0)
        if not self.match:
            return
        for r in self.match.rounds:
            row = self.table.rowCount()
            self.table.insertRow(row)
            item_rid = QTableWidgetItem(f"{r.round_id}")
            item_s = QTableWidgetItem(f"{r.serve_ts:.3f}")
            item_e = QTableWidgetItem(f"{r.end_ts:.3f}")
            item_w = QTableWidgetItem(r.winner)
            item_sa = QTableWidgetItem(f"{r.score_a}")
            item_sb = QTableWidgetItem(f"{r.score_b}")
            for it in [item_rid, item_s, item_e, item_w, item_sa, item_sb]:
                it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            item_rid.setToolTip("点击预览该回合")
            self.table.setItem(row, 0, item_rid)
            self.table.setItem(row, 1, item_s)
            self.table.setItem(row, 2, item_e)
            self.table.setItem(row, 3, item_w)
            self.table.setItem(row, 4, item_sa)
            self.table.setItem(row, 5, item_sb)
        self.table.scrollToBottom()

    def on_render(self):
        if not self.clip_svc:
            self.log("请先加载视频/标记json! ")
            return
        if not self.match or len(self.match.rounds) == 0:
            self.log("还没有任何回合记录, 无法渲染")
            return
        out_path = self.edt_out.text().strip()
        if not out_path:
            self.log("请选择输出路径! ")
            return
        render_started_at = time.perf_counter()
        video_path = self.match.video_path
        team_a = self.edt_team_a.text().strip() or "A队"
        team_b = self.edt_team_b.text().strip() or "B队"
        total_dur = self.clip_svc.get_total_valid_duration()

        dlg = ScoreboardDialog(self, video_path, self.match, team_a, team_b, total_dur)
        ret = dlg.exec()
        if ret != QDialog.DialogCode.Accepted:
            self.render_started_at = None
            self.log("已取消渲染")
            return
        opts = dlg.get_options()
        self.render_started_at = render_started_at

        self.log("开始渲染...( 剪辑+烧录记分牌) " if opts.enabled
             else "开始渲染...")
        self.btn_render.setEnabled(False)
        self.progress_bar.setValue(0)
        self.label_eta.setText("预估剩余: 计算中...")

        self.export_thread = ExportThread(
            self.clip_svc, self.match, opts, out_path,
            team_a, team_b
        )
        self.export_thread.progress_signal.connect(self.on_progress_update)
        self.export_thread.finished_signal.connect(self.on_render_done)
        self.export_thread.start()

    def on_progress_update(self, pct: int, eta_text: str):
        self.progress_bar.setValue(pct)
        self.label_eta.setText(f"预估剩余: {eta_text}")

    def on_render_done(self, ok: bool, msg: str):
        self.log(msg)
        self.btn_render.setEnabled(True)
        elapsed = 0.0
        if self.render_started_at is not None:
            elapsed = time.perf_counter() - self.render_started_at
            self.render_started_at = None
        hours = int(elapsed // 3600)
        minutes = int((elapsed % 3600) // 60)
        seconds = elapsed % 60
        elapsed_text = f"{hours:02d}:{minutes:02d}:{seconds:05.2f}"
        self.log(f"总用时: {elapsed_text}")
        if ok:
            self.progress_bar.setValue(100)
            self.label_eta.setText("预估剩余: 00:00")
            title = "渲染完成"
        else:
            self.label_eta.setText("预估剩余: --:--")
            title = "渲染失败"

        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self, title, f"{msg}")
