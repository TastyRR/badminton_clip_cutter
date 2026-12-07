import sys
import time
import os
import subprocess
from pathlib import Path
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                               QPushButton, QLineEdit, QFileDialog, QTableWidget, QTableWidgetItem,
                               QTextEdit, QLabel, QProgressBar, QSlider, QSizePolicy,
                               QInputDialog, QDialog, QCheckBox, QRadioButton, QButtonGroup,
                               QComboBox, QDialogButtonBox, QGroupBox, QSpinBox, QDateEdit)
from PySide6.QtCore import Qt, QThread, Signal, QUrl, QTimer, QSize, QDate
from PySide6.QtGui import QPixmap, QPainter, QFont, QFontMetrics, QColor, QPen
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from models.match import MatchInfo, Round
from services.clip_service import ClipService
from services.scoreboard import (ScoreboardOptions, POSITIONS, QUALITY_CRF, TMP_DIR, FFMPEG_EXE,
                                 burn_overlay_video, probe_size)


class ExportThread(QThread):
    progress_signal = Signal(int, str)
    finished_signal = Signal(bool, str)

    def __init__(self, clip_svc, match, opts, out_path, team_a, team_b):
        super().__init__()
        self.clip_svc = clip_svc
        self.match = match
        self.opts = opts
        self.out_path = out_path
        self.team_a = team_a[:20]
        self.team_b = team_b[:20]
        self.total = max(0.001, clip_svc.get_total_valid_duration())

    def _emit(self, pct: float, cur_sec: float):
        pct = max(0, min(99, int(pct)))
        remain = max(0.0, self.total - cur_sec)
        m, s = int(remain // 60), int(remain % 60)
        self.progress_signal.emit(pct, f"{m:02d}:{s:02d}")

    def _p1(self, cur_sec: float):
        self._emit(20.0 * cur_sec / self.total, cur_sec)

    def _p2(self, cur_sec: float):
        frac = min(1.0, cur_sec / self.total)
        self._emit(20 + 80 * frac, cur_sec)

    def run(self):
        out_dir = os.path.dirname(os.path.abspath(self.out_path)) or "."
        base = os.path.splitext(os.path.basename(self.out_path))[0]
        clean_path = os.path.join(out_dir, f"__clean_{base}.mp4")
        crf = QUALITY_CRF.get(self.opts.quality, 23)
        try:
            if not self.opts.enabled:
                ok, msg = self.clip_svc.render_with_progress(
                    self.out_path, False, crf,
                    total_dur=self.total,
                    progress_callback=lambda c: self._emit(100.0 * c / self.total, c)
                )
                self.finished_signal.emit(ok, msg if ok else f"导出失败: {msg}")
                return

            ok, msg = self.clip_svc.render_with_progress(
                clean_path, False, min(crf, 18),
                total_dur=self.total,
                progress_callback=self._p1
            )
            if not ok:
                self.finished_signal.emit(False, f"拼接失败: {msg}")
                return

            w, h = probe_size(clean_path)
            # ========== B方案入口: 替换原来build_ass + burn_subtitles ==========
            ok, msg = burn_overlay_video(
                clean_video=clean_path,
                out_video=self.out_path,
                match=self.match,
                total_dur=self.total,
                opts=self.opts,
                width=w,
                height=h,
                team_a=self.team_a,
                team_b=self.team_b,
                crf=crf,
                progress_cb=self._p2,
                cwd=out_dir
            )
            self.finished_signal.emit(ok, msg if ok else f"导出失败: {msg}")

        except Exception as e:
            self.finished_signal.emit(False, f"异常: {str(e)}")
        finally:
            # 只清理clean视频, png临时文件已经在burn_overlay_video内部自动清理
            try:
                if os.path.exists(clean_path):
                    os.remove(clean_path)
            except Exception:
                pass


class ScoreboardDialog(QDialog):
    def __init__(self, parent, video_path: str, match, team_a: str, team_b: str, total_dur: float):
        super().__init__(parent)
        self.setWindowTitle("导出设置")
        self.resize(1000, 560)
        self.video_path = video_path
        self.match = match
        self.team_a = team_a[:20]
        self.team_b = team_b[:20]
        self.total_dur = total_dur

        self.bg_pix: QPixmap | None = None

        root = QHBoxLayout(self)

        left_layout = QVBoxLayout()
        self.lbl_preview = QLabel("正在加载视频背景帧...")
        self.lbl_preview.setMinimumSize(560, 340)
        self.lbl_preview.setStyleSheet("border:1px solid #777; background:#222222;")
        self.lbl_preview.setAlignment(Qt.AlignCenter)
        left_layout.addWidget(self.lbl_preview)
        root.addLayout(left_layout, stretch=3)

        right = QVBoxLayout()
        right.setSpacing(10)
        root.addLayout(right, stretch=2)

        self.chk_enabled = QCheckBox("启用记分牌")
        self.chk_enabled.setChecked(True)
        right.addWidget(self.chk_enabled)

        self.grp = QGroupBox("记分牌设置")
        g = QVBoxLayout(self.grp)

        g.addWidget(QLabel("位置"))
        pos_row = QHBoxLayout()
        self.pos_group = QButtonGroup(self)
        self.pos_buttons = {}
        for i, name in enumerate(POSITIONS):
            rb = QRadioButton(name)
            rb.setFocusPolicy(Qt.NoFocus)
            self.pos_group.addButton(rb, i)
            self.pos_buttons[name] = rb
            pos_row.addWidget(rb)
            if i == 0:
                rb.setChecked(True)
        g.addLayout(pos_row)

        g.addWidget(QLabel("记分牌大小"))
        self.sld_size = QSlider(Qt.Horizontal)
        self.sld_size.setRange(60, 200)
        self.sld_size.setValue(100)
        self.sld_size.setFocusPolicy(Qt.NoFocus)
        g.addWidget(self.sld_size)

        # ========== 移除透明度滑块, 这一块删掉了 ==========
        # g.addWidget(QLabel("记分牌透明度( 黑色底) "))
        # self.sld_opacity = QSlider(Qt.Horizontal)
        # self.sld_opacity.setRange(5, 100)
        # self.sld_opacity.setValue(70)
        # self.sld_opacity.setFocusPolicy(Qt.NoFocus)
        # g.addWidget(self.sld_opacity)

        g.addWidget(QLabel("视频质量"))
        self.cmb_quality = QComboBox()
        self.cmb_quality.addItems(["无损", "高", "中", "低"])
        self.cmb_quality.setCurrentText("高")
        self.cmb_quality.setFocusPolicy(Qt.NoFocus)
        g.addWidget(self.cmb_quality)

        right.addWidget(self.grp)
        right.addStretch(1)

        self.tip = QLabel("提示: 带记分牌版本需要二次编码, 耗时较长\n⚠ 预览为模拟效果, 底板固定纯黑不透明, 最终效果以输出视频为准\n队名最大20字符")
        self.tip.setStyleSheet("color:#888;")
        right.addWidget(self.tip)

        box = QDialogButtonBox()
        self.btn_ok = box.addButton("开始渲染", QDialogButtonBox.AcceptRole)
        self.btn_cancel = box.addButton("取消", QDialogButtonBox.RejectRole)
        self.btn_ok.setFocusPolicy(Qt.NoFocus)
        self.btn_cancel.setFocusPolicy(Qt.NoFocus)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        right.addWidget(box)

        self.chk_enabled.toggled.connect(self._on_enabled)
        self.chk_enabled.toggled.connect(self.render_preview)
        self.pos_group.buttonClicked.connect(self.render_preview)
        self.sld_size.valueChanged.connect(self.render_preview)
        # 删掉透明度滑块信号绑定
        # self.sld_opacity.valueChanged.connect(self.render_preview)

        self._on_enabled(True)
        QTimer.singleShot(0, self.load_background_frame)

    def _on_enabled(self, on: bool):
        self.grp.setEnabled(on)
        self.render_preview()

    def get_options(self) -> ScoreboardOptions:
        pos = "左上"
        for name, rb in self.pos_buttons.items():
            if rb.isChecked():
                pos = name
                break
        # 固定 opacity=100, 不再读取滑块
        return ScoreboardOptions(
            enabled=self.chk_enabled.isChecked(),
            position=pos,
            scale=self.sld_size.value() / 60.0,
            opacity=100,
            quality=self.cmb_quality.currentText(),
        )

    def load_background_frame(self):
        import uuid
        tmp_filename = f"bg_{uuid.uuid4()}.png"
        tmp_png_abs = str(TMP_DIR / tmp_filename)
        video_abs = str(Path(self.video_path).resolve())

        cmd = [
            str(FFMPEG_EXE), "-y",
            "-i", video_abs,
            "-vf", "select=gte(n\\,0)",
            "-frames:v", "1",
            tmp_filename
        ]
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(TMP_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
                text=True,
                errors="replace"
            )
            proc.communicate()
            pix = QPixmap(tmp_png_abs)
            if not pix.isNull():
                self.bg_pix = pix
        except Exception:
            pass
        try:
            os.unlink(tmp_png_abs)
        except Exception:
            pass
        self.render_preview()

    def render_preview(self):
        opts = self.get_options()
        w_label = self.lbl_preview.width()
        h_label = self.lbl_preview.height()

        def draw_scoreboard_panel(painter, canvas_x, canvas_y, canvas_w, canvas_h):
            """内部辅助: 绘制自适应比分牌面板
            canvas_x, canvas_y: 绘制区域左上角
            canvas_w, canvas_h: 绘制区域宽高
            """
            fw_base = int(canvas_h * 0.038)
            fs = max(12, int(fw_base * opts.scale))
            font = QFont("Microsoft YaHei", fs)
            font.setBold(True)
            painter.setFont(font)

            ta = self.team_a[:20]
            tb = self.team_b[:20]

            th = fs
            pad_outer = int(fs * 0.45)
            pad_inner = int(fs * 0.3)

            metrics = QFontMetrics(painter.font())
            ta_w = metrics.boundingRect(ta).width()
            tb_w = metrics.boundingRect(tb).width()
            col_name_w = max(ta_w, tb_w)
            col_score_w = metrics.boundingRect("00").width()
            cell_h = max(th + 16, int(fs * 1.7))

            total_w = col_name_w + pad_inner + col_score_w + pad_outer * 2
            total_h = cell_h * 2 + pad_outer * 2
            edge = int(canvas_h * 0.028)

            # 标准锚点: 基于绘制区域左上角 + 区域宽高计算
            if opts.position == "左上":
                board_x = canvas_x + edge
                board_y = canvas_y + edge
            elif opts.position == "右上":
                board_x = canvas_x + canvas_w - total_w - edge
                board_y = canvas_y + edge
            elif opts.position == "左下":
                board_x = canvas_x + edge
                board_y = canvas_y + canvas_h - total_h - edge
            else:  # 右下
                board_x = canvas_x + canvas_w - total_w - edge
                board_y = canvas_y + canvas_h - total_h - edge

            alpha = 255
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(board_x, board_y, total_w, total_h, 4, 4)

            t_a_name_x = board_x + pad_outer
            t_a_name_y = board_y + pad_outer
            t_a_score_x = board_x + pad_outer + col_name_w + pad_inner
            t_a_score_y = board_y + pad_outer

            t_b_name_x = board_x + pad_outer
            t_b_name_y = board_y + pad_outer + cell_h
            t_b_score_x = board_x + pad_outer + col_name_w + pad_inner
            t_b_score_y = board_y + pad_outer + cell_h

            painter.setPen(QColor(255, 255, 255))
            painter.drawText(t_a_name_x, t_a_name_y, col_name_w, cell_h, Qt.AlignLeft | Qt.AlignVCenter, ta)
            painter.drawText(t_a_score_x, t_a_score_y, col_score_w, cell_h, Qt.AlignRight | Qt.AlignVCenter, "0")
            painter.drawText(t_b_name_x, t_b_name_y, col_name_w, cell_h, Qt.AlignLeft | Qt.AlignVCenter, tb)
            painter.drawText(t_b_score_x, t_b_score_y, col_score_w, cell_h, Qt.AlignRight | Qt.AlignVCenter, "0")

        if self.bg_pix is None or self.bg_pix.isNull():
            out_pix = QPixmap(w_label, h_label)
            out_pix.fill(QColor("#141414"))
            painter = QPainter(out_pix)
            w_canvas = w_label
            h_canvas = int(w_canvas * 9 / 16)
            if h_canvas > h_label:
                h_canvas = h_label
                w_canvas = int(h_canvas * 16 / 9)
            x0 = (w_label - w_canvas) // 2
            y0 = (h_label - h_canvas) // 2
            painter.fillRect(x0, y0, w_canvas, h_canvas, QColor("#17553f"))
            pen = QPen(QColor(255, 255, 255, 150))
            pen.setWidth(max(1, w_canvas // 500))
            painter.setPen(pen)
            m = int(w_canvas * 0.06)
            painter.drawRect(x0 + m, y0 + m, w_canvas - 2 * m, h_canvas - 2 * m)
            painter.drawLine(x0 + w_canvas // 2, y0 + m, x0 + w_canvas // 2, y0 + h_canvas - m)
            painter.drawLine(x0 + m, y0 + h_canvas // 2, x0 + w_canvas - m, y0 + h_canvas // 2)

            if opts.enabled:
                draw_scoreboard_panel(painter, x0, y0, w_canvas, h_canvas)
            painter.end()
            self.lbl_preview.setPixmap(out_pix)
            return

        scaled_bg = self.bg_pix.scaled(w_label, h_label, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        out_pix = QPixmap(scaled_bg.size())
        out_pix.fill(Qt.transparent)
        painter = QPainter(out_pix)
        painter.drawPixmap(0, 0, scaled_bg)

        if opts.enabled:
            draw_scoreboard_panel(painter, 0, 0, scaled_bg.width(), scaled_bg.height())
        painter.end()
        self.lbl_preview.setPixmap(out_pix)


    def closeEvent(self, event):
        self.bg_pix = None
        super().closeEvent(event)


class ClickableVideoWidget(QVideoWidget):
    clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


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

        self.base_step = 0.5
        self.max_step = 4.0
        self.current_step = self.base_step
        self.key_hold_timer = QTimer()
        self.key_hold_timer.setInterval(120)
        self.key_hold_timer.timeout.connect(self.on_key_hold_tick)
        self.hold_direction = 0
        self.hold_start_time = 0
        self.accelerate_threshold_ms = 300
        self.base_rate = 2.0
        self.max_rate = 4.0
        self._rate_set = False

        self.media_player = QMediaPlayer()
        self.audio_out = QAudioOutput()
        self.video_widget = ClickableVideoWidget()
        self.video_widget.setAspectRatioMode(Qt.KeepAspectRatio)
        self.media_player.setAudioOutput(self.audio_out)
        self.media_player.setVideoOutput(self.video_widget)
        self.video_widget.clicked.connect(self.on_play_pause)

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setSpacing(8)

        top_h_layout = QHBoxLayout()
        top_h_layout.setSpacing(10)
        root_layout.addLayout(top_h_layout)

        video_v_layout = QVBoxLayout()
        video_v_layout.setSpacing(6)
        top_h_layout.addLayout(video_v_layout, stretch=2)

        self.video_container = QWidget()
        video_container_layout = QVBoxLayout(self.video_container)
        video_container_layout.setContentsMargins(0, 0, 0, 0)
        video_container_layout.addWidget(self.video_widget)
        video_v_layout.addWidget(self.video_container)

        play_layout = QHBoxLayout()
        self.btn_play = QPushButton("播放/暂停")
        self.btn_play.setFocusPolicy(Qt.NoFocus)
        self.slider_pos = QSlider(Qt.Horizontal)
        self.label_time = QLabel("00:00 / 00:00")
        play_layout.addWidget(self.btn_play)
        play_layout.addWidget(self.slider_pos, stretch=1)
        play_layout.addWidget(self.label_time)
        video_v_layout.addLayout(play_layout)

        render_layout = QHBoxLayout()
        self.edt_out = QLineEdit()
        self.edt_out.setPlaceholderText("输出剪辑视频路径...")
        self.btn_select_out = QPushButton("选择输出")
        self.btn_select_out.setFocusPolicy(Qt.NoFocus)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.label_eta = QLabel("预估剩余: 00:00")
        self.btn_render = QPushButton("开始渲染")
        self.btn_render.setFocusPolicy(Qt.NoFocus)

        render_layout.addWidget(self.edt_out, stretch=1)
        render_layout.addWidget(self.btn_select_out)
        render_layout.addWidget(self.progress_bar, stretch=3)
        render_layout.addWidget(self.label_eta)
        render_layout.addWidget(self.btn_render)
        video_v_layout.addLayout(render_layout)

        right_v_layout = QVBoxLayout()
        right_v_layout.setSpacing(8)
        top_h_layout.addLayout(right_v_layout, stretch=1)

        top_btn_layout = QHBoxLayout()
        self.btn_select_video = QPushButton("选择源视频")
        self.btn_select_video.setFocusPolicy(Qt.NoFocus)
        self.btn_load_json = QPushButton("加载标记")
        self.btn_load_json.setFocusPolicy(Qt.NoFocus)
        self.btn_save_json = QPushButton("保存标记")
        self.btn_save_json.setFocusPolicy(Qt.NoFocus)
        top_btn_layout.addWidget(self.btn_select_video)
        top_btn_layout.addWidget(self.btn_load_json)
        top_btn_layout.addWidget(self.btn_save_json)
        right_v_layout.addLayout(top_btn_layout)

        name_input_layout = QHBoxLayout()
        self.edt_team_a = QLineEdit()
        self.edt_team_a.setPlaceholderText("A队名称(最多20字符)")
        self.edt_team_a.setText("A")
        self.edt_team_b = QLineEdit()
        self.edt_team_b.setPlaceholderText("B队名称(最多20字符)")
        self.edt_team_b.setText("B")
        name_input_layout.addWidget(QLabel("A队: "))
        name_input_layout.addWidget(self.edt_team_a)
        name_input_layout.addWidget(QLabel("B队: "))
        name_input_layout.addWidget(self.edt_team_b)
        right_v_layout.addLayout(name_input_layout)

        match_date_layout = QHBoxLayout()
        self.edt_match_date = QDateEdit(QDate.currentDate())
        self.edt_match_date.setCalendarPopup(True)
        self.edt_match_date.setDisplayFormat("yyyy-MM-dd")
        match_date_layout.addWidget(QLabel("比赛日期: "))
        match_date_layout.addWidget(self.edt_match_date)
        match_date_layout.addStretch(1)
        right_v_layout.addLayout(match_date_layout)

        btn_layout = QHBoxLayout()
        self.btn_serve = QPushButton("记录发球")
        self.btn_serve.setFocusPolicy(Qt.NoFocus)
        self.btn_score_a = QPushButton("A得分")
        self.btn_score_a.setFocusPolicy(Qt.NoFocus)
        self.btn_score_b = QPushButton("B得分")
        self.btn_score_b.setFocusPolicy(Qt.NoFocus)
        btn_layout.addWidget(self.btn_serve)
        btn_layout.addWidget(self.btn_score_a)
        btn_layout.addWidget(self.btn_score_b)
        right_v_layout.addLayout(btn_layout)

        status_layout = QHBoxLayout()
        self.label_mark_status = QLabel("打点状态: 等待按S / 点击[ 记录发球] ")
        self.label_score = QLabel(f"当前比分 {self.score_a} : {self.score_b}")
        status_layout.addWidget(self.label_mark_status)
        status_layout.addWidget(self.label_score)
        right_v_layout.addLayout(status_layout)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["回合数", "开始时间", "结束时间", "得分方", "A队分数", "B队分数"])
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setColumnWidth(0, 70)
        self.table.setColumnWidth(1, 100)
        self.table.setColumnWidth(2, 100)
        self.table.setColumnWidth(3, 80)
        self.table.setColumnWidth(4, 80)
        self.table.setColumnWidth(5, 80)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.cellClicked.connect(self.on_table_cell_click)
        self.table.cellDoubleClicked.connect(self.on_table_cell_double_click)
        right_v_layout.addWidget(self.table, stretch=1)

        # 撤销 + 清空 横向布局
        undo_h_layout = QHBoxLayout()
        undo_h_layout.setSpacing(6)
        undo_h_layout.setContentsMargins(0,0,0,0)

        self.btn_undo_last = QPushButton("撤销上一回合")
        self.btn_undo_last.setFocusPolicy(Qt.NoFocus)
        self.btn_clear_all = QPushButton("清空标记")
        self.btn_clear_all.setFocusPolicy(Qt.NoFocus)
        self.btn_clear_all.setStyleSheet("color:#c0392b;")

        undo_h_layout.addWidget(self.btn_undo_last)
        undo_h_layout.addWidget(self.btn_clear_all)
        right_v_layout.addLayout(undo_h_layout)


        root_layout.addWidget(QLabel("控制台日志: "))
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFixedHeight(160)
        root_layout.addWidget(self.log_text)

        self.btn_select_video.clicked.connect(self.on_select_video)
        self.btn_load_json.clicked.connect(self.on_load_json)
        self.btn_save_json.clicked.connect(self.on_save_json)
        self.btn_select_out.clicked.connect(self.on_select_out)
        self.btn_render.clicked.connect(self.on_render)
        self.btn_play.clicked.connect(self.on_play_pause)
        self.media_player.positionChanged.connect(self.on_player_pos_changed)
        self.media_player.durationChanged.connect(self.on_player_duration_changed)
        self.slider_pos.sliderMoved.connect(self.on_slider_moved)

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
        now = time.time() * 1000
        held_ms = now - self.hold_start_time
        print(f"[tick] direction={self.hold_direction}, held={held_ms}")
        rate = self.base_rate   # 提前定义rate
        if self.hold_direction == 0:
            self.key_hold_timer.stop()
            self._rate_set = False
            return

        if held_ms < self.accelerate_threshold_ms:
            self._rate_set = False
            return

        if not self._rate_set:
            # [ 仅一次] 只在这里调用一次 setPlaybackRate
            print(f"长按加速播放, 倍速={rate:.2f}")
            if self.hold_direction == -1:
                self.media_player.setPlaybackRate(-rate)
            else:
                self.media_player.setPlaybackRate(rate)
            self._rate_set = True
        else:
            # 已经设置过倍速, 只打印, 不调用播放器API
            print(f"长按保持倍速={rate:.2f}")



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

    def keyPressEvent(self, event):
        key = event.key()
        if event.isAutoRepeat():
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
        elif key == Qt.Key_Left:
            self.hold_direction = -1
            self.current_step = self.base_step
            self.hold_start_time = time.time() * 1000
            self.seek_by_second(-self.current_step)
            self.key_hold_timer.start()
            event.accept()
            return
        elif key == Qt.Key_Right:
            self.hold_direction = 1
            self.current_step = self.base_step
            self.hold_start_time = time.time() * 1000
            self.seek_by_second(self.current_step)
            self.key_hold_timer.start()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        key = event.key()
        if key in (Qt.Key_Left, Qt.Key_Right):
            self.key_hold_timer.stop()
            self.hold_direction = 0
            self.media_player.setPlaybackRate(1.0)
            self._rate_set = False
        super().keyReleaseEvent(event)

    def on_select_video(self):
        fp, _ = QFileDialog.getOpenFileName(self, "选择视频", "", "视频文件 (*.mp4 *.mkv *.mov)")
        if not fp:
            return
        self.media_player.setSource(QUrl.fromLocalFile(fp))
        self.media_player.setPosition(0)
        self.match = MatchInfo(
            team_a_name=self.edt_team_a.text().strip(),
            team_b_name=self.edt_team_b.text().strip(),
            video_path=fp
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
        QTimer.singleShot(50, self.video_widget.update)
        QTimer.singleShot(100, self.video_widget.repaint)

    def on_play_pause(self):
        if self.media_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media_player.pause()
        else:
            self.media_player.play()

    def on_player_pos_changed(self, pos_ms):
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
        self.media_player.setSource(QUrl.fromLocalFile(self.match.video_path))
        self.media_player.setPosition(0)
        self.edt_out.clear()
        self.edt_team_a.setText(self.match.team_a_name)
        self.edt_team_b.setText(self.match.team_b_name)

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
        return f"{team_a}_{team_b}_{match_date}"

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


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()

    class Keep169RatioWidget(QWidget):
        def __init__(self, parent=None):
            super().__init__(parent)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            self.video_widget = None

        def sizeHint(self):
            return QSize(160, 90)

        def resizeEvent(self, event):
            super().resizeEvent(event)
            if not self.video_widget:
                return
            w = self.width()
            h = int(w * 9 / 16)
            if h > self.height():
                h = self.height()
                w = int(h * 16 / 9)
            x = (self.width() - w) // 2
            y = (self.height() - h) // 2
            self.video_widget.setGeometry(x, y, w, h)

    old_container = w.video_container
    w.video_container = Keep169RatioWidget()
    w.video_container.video_widget = w.video_widget
    old_container_layout = old_container.layout()
    old_container_layout.removeWidget(w.video_widget)
    w.video_container.setLayout(QVBoxLayout())
    w.video_container.layout().setContentsMargins(0, 0, 0, 0)
    w.video_container.layout().addWidget(w.video_widget)
    old_container.parent().layout().replaceWidget(old_container, w.video_container)
    old_container.deleteLater()

    w.show()
    sys.exit(app.exec())
