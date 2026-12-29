import os
import subprocess
import tempfile
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QPainter, QFont, QFontMetrics, QColor, QPen
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QLabel, QCheckBox,
                               QGroupBox, QRadioButton, QButtonGroup, QSlider,
                               QComboBox, QDialogButtonBox)
from services.scoreboard import ScoreboardOptions, POSITIONS, FFMPEG_EXE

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
        video_abs = str(Path(self.video_path).resolve())
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        error = ""
        try:
            with tempfile.TemporaryDirectory(prefix="badminton-background-") as tmp:
                tmp_png = Path(tmp) / "background.png"
                cmd = [
                    str(FFMPEG_EXE), "-y",
                    "-i", video_abs,
                    "-vf", "select=gte(n\\,0)",
                    "-frames:v", "1",
                    str(tmp_png),
                ]
                proc = subprocess.run(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    creationflags=creationflags, text=True, errors="replace",
                )
                if proc.returncode != 0:
                    error = proc.stderr.strip()[-300:] or f"ffmpeg 返回码: {proc.returncode}"
                else:
                    pix = QPixmap(str(tmp_png))
                    if pix.isNull():
                        error = "无法加载提取的视频帧"
                    else:
                        self.bg_pix = pix
        except OSError as exc:
            error = str(exc)
        if error:
            self.tip.setText(f"{self.tip.text()}\n背景帧加载失败: {error}")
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
