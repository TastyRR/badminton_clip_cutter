from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit,
                               QTableWidget, QTableWidgetItem, QTextEdit, QLabel,
                               QProgressBar, QFileDialog, QDateEdit)
from ui.video_widgets import Keep169RatioWidget, VideoPositionSlider


def setup_main_window_layout(window):
    central = QWidget()
    window.setCentralWidget(central)
    root_layout = QVBoxLayout(central)
    root_layout.setSpacing(8)

    top_h_layout = QHBoxLayout()
    top_h_layout.setSpacing(10)
    root_layout.addLayout(top_h_layout)

    video_v_layout = QVBoxLayout()
    video_v_layout.setSpacing(6)
    top_h_layout.addLayout(video_v_layout, stretch=2)

    window.video_container = Keep169RatioWidget(window.video_widget)
    video_v_layout.addWidget(window.video_container)

    play_layout = QHBoxLayout()
    window.btn_play = QPushButton("播放/暂停")
    window.btn_play.setFocusPolicy(Qt.NoFocus)
    window.slider_pos = VideoPositionSlider()
    window.slider_pos.setToolTip(
        "方向键左：后退 2 秒，长按每 0.5 秒后退 2 秒\n"
        "方向键右：前进 0.5 秒，长按每 0.5 秒跳转一次，"
        "每 2 秒幅度翻倍，单次最多前进 16 秒\n"
        "按住时暂停播放，松开后恢复原播放状态"
    )
    window.label_time = QLabel("00:00 / 00:00")
    play_layout.addWidget(window.btn_play)
    play_layout.addWidget(window.slider_pos, stretch=1)
    play_layout.addWidget(window.label_time)
    video_v_layout.addLayout(play_layout)

    render_layout = QHBoxLayout()
    window.edt_out = QLineEdit()
    window.edt_out.setPlaceholderText("输出剪辑视频路径...")
    window.btn_select_out = QPushButton("选择输出")
    window.btn_select_out.setFocusPolicy(Qt.NoFocus)
    window.progress_bar = QProgressBar()
    window.progress_bar.setRange(0, 100)
    window.label_eta = QLabel("预估剩余: 00:00")
    window.btn_render = QPushButton("开始渲染")
    window.btn_render.setFocusPolicy(Qt.NoFocus)

    render_layout.addWidget(window.edt_out, stretch=1)
    render_layout.addWidget(window.btn_select_out)
    render_layout.addWidget(window.progress_bar, stretch=3)
    render_layout.addWidget(window.label_eta)
    render_layout.addWidget(window.btn_render)
    video_v_layout.addLayout(render_layout)

    right_v_layout = QVBoxLayout()
    right_v_layout.setSpacing(8)
    top_h_layout.addLayout(right_v_layout, stretch=1)

    top_btn_layout = QHBoxLayout()
    window.btn_select_video = QPushButton("选择源视频")
    window.btn_select_video.setFocusPolicy(Qt.NoFocus)
    window.btn_load_json = QPushButton("加载标记")
    window.btn_load_json.setFocusPolicy(Qt.NoFocus)
    window.btn_save_json = QPushButton("保存标记")
    window.btn_save_json.setFocusPolicy(Qt.NoFocus)
    top_btn_layout.addWidget(window.btn_select_video)
    top_btn_layout.addWidget(window.btn_load_json)
    top_btn_layout.addWidget(window.btn_save_json)
    right_v_layout.addLayout(top_btn_layout)

    name_input_layout = QHBoxLayout()
    window.edt_team_a = QLineEdit()
    window.edt_team_a.setPlaceholderText("A队名称(最多20字符)")
    window.edt_team_a.setText("A")
    window.edt_team_b = QLineEdit()
    window.edt_team_b.setPlaceholderText("B队名称(最多20字符)")
    window.edt_team_b.setText("B")
    name_input_layout.addWidget(QLabel("A队: "))
    name_input_layout.addWidget(window.edt_team_a)
    name_input_layout.addWidget(QLabel("B队: "))
    name_input_layout.addWidget(window.edt_team_b)
    right_v_layout.addLayout(name_input_layout)

    match_date_layout = QHBoxLayout()
    window.edt_match_date = QDateEdit(QDate.currentDate())
    window.edt_match_date.setCalendarPopup(True)
    window.edt_match_date.setDisplayFormat("yyyy-MM-dd")
    match_date_layout.addWidget(QLabel("比赛日期: "))
    match_date_layout.addWidget(window.edt_match_date)
    match_date_layout.addStretch(1)
    right_v_layout.addLayout(match_date_layout)

    btn_layout = QHBoxLayout()
    window.btn_serve = QPushButton("记录发球")
    window.btn_serve.setFocusPolicy(Qt.NoFocus)
    window.btn_score_a = QPushButton("A得分")
    window.btn_score_a.setFocusPolicy(Qt.NoFocus)
    window.btn_score_b = QPushButton("B得分")
    window.btn_score_b.setFocusPolicy(Qt.NoFocus)
    btn_layout.addWidget(window.btn_serve)
    btn_layout.addWidget(window.btn_score_a)
    btn_layout.addWidget(window.btn_score_b)
    right_v_layout.addLayout(btn_layout)

    status_layout = QHBoxLayout()
    window.label_mark_status = QLabel("打点状态: 等待按S / 点击[ 记录发球] ")
    window.label_score = QLabel(f"当前比分 {window.score_a} : {window.score_b}")
    status_layout.addWidget(window.label_mark_status)
    status_layout.addWidget(window.label_score)
    right_v_layout.addLayout(status_layout)

    window.table = QTableWidget()
    window.table.verticalHeader().hide()
    window.table.setColumnCount(6)
    window.table.setHorizontalHeaderLabels(["回合数", "开始时间", "结束时间", "得分方", "A队分数", "B队分数"])
    window.table.setFocusPolicy(Qt.NoFocus)
    window.table.setColumnWidth(0, 70)
    window.table.setColumnWidth(1, 100)
    window.table.setColumnWidth(2, 100)
    window.table.setColumnWidth(3, 80)
    window.table.setColumnWidth(4, 80)
    window.table.setColumnWidth(5, 80)
    window.table.horizontalHeader().setStretchLastSection(False)
    window.table.cellClicked.connect(window.on_table_cell_click)
    window.table.cellDoubleClicked.connect(window.on_table_cell_double_click)
    right_v_layout.addWidget(window.table, stretch=1)

    # 撤销 + 清空 横向布局
    undo_h_layout = QHBoxLayout()
    undo_h_layout.setSpacing(6)
    undo_h_layout.setContentsMargins(0,0,0,0)

    window.btn_undo_last = QPushButton("撤销上一回合")
    window.btn_undo_last.setFocusPolicy(Qt.NoFocus)
    window.btn_clear_all = QPushButton("清空标记")
    window.btn_clear_all.setFocusPolicy(Qt.NoFocus)
    window.btn_clear_all.setStyleSheet("color:#c0392b;")

    undo_h_layout.addWidget(window.btn_undo_last)
    undo_h_layout.addWidget(window.btn_clear_all)
    right_v_layout.addLayout(undo_h_layout)


    root_layout.addWidget(QLabel("控制台日志: "))
    window.log_text = QTextEdit()
    window.log_text.setReadOnly(True)
    window.log_text.setFixedHeight(160)
    root_layout.addWidget(window.log_text)
