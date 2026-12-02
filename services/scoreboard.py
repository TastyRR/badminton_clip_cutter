"""记分牌叠加服务：生成 ASS 字幕 + 二次编码烧录"""
import os
import re
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
FFMPEG_EXE = BASE_DIR / "bin" / "ffmpeg.exe"
TMP_DIR = BASE_DIR / "tmp"
TMP_DIR.mkdir(exist_ok=True)

POSITIONS = ["左上", "右上", "左下", "右下"]
ALIGN = {"左上": 7, "右上": 9, "左下": 1, "右下": 3}
QUALITY_CRF = {"无损": 0, "高": 18, "中": 23, "低": 28}


@dataclass
class ScoreboardOptions:
    enabled: bool = True
    position: str = "左上"
    scale: float = 1.0
    opacity: int = 70
    quality: str = "高"


def ass_time(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h:01d}:{m:02d}:{s:05.2f}"


def probe_size(video_path: str, ffmpeg: str | Path = FFMPEG_EXE) -> tuple[int, int]:
    ffmpeg_path = Path(ffmpeg)
    ffprobe = ffmpeg_path.with_name("ffprobe.exe")
    cmd = [str(ffprobe), "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height", "-of", "csv=p=0", video_path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if r.returncode == 0 and r.stdout.strip():
            parts = r.stdout.strip().splitlines()[0].split(",")
            w, h = int(parts[0]), int(parts[1])
            if w > 0 and h > 0:
                return w, h
    except Exception:
        pass
    return 1920, 1080


def build_ass(match, opts: ScoreboardOptions, width: int, height: int, total_dur: float, team_a: str, team_b: str) -> str:
    lines = []
    # 收集所有回合时间轴
    timeline = []
    sa, sb = 0, 0
    for r in match.rounds:
        timeline.append((r.serve_ts, r.end_ts, r.score_a, r.score_b))
    # 兜底：0到第一个回合
    if not timeline:
        timeline = [(0.0, total_dur, 0, 0)]
    else:
        first_s, _, fsa, fsb = timeline[0]
        if first_s > 0:
            timeline.insert(0, (0.0, first_s, 0, 0))
        # 最后一段到视频末尾
        last_e, _, lsa, lsb = timeline[-1]
        if last_e < total_dur:
            timeline.append((last_e, total_dur, lsa, lsb))

    alpha = int(round(255 * (1 - opts.opacity / 100.0)))
    alpha = max(20, min(255, alpha))
    back = f"&H{alpha:02X}000000"

    # 字号、边距
    base_fsize = int(height * 0.042)
    fsize = max(16, int(base_fsize * opts.scale))
    mh = 20
    mv = 20

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        # SB样式：用来撑开固定矩形黑底板，BorderStyle=3
        f"Style: SB,Microsoft YaHei,{fsize},&H00000000,&H00000000,&H00000000,"
        f"{back},0,0,0,0,100,100,0,0,3,0,0,5,{mh},{mh},{mv},1\n"
        # Text样式：文字，无背景，白色加粗
        f"Style: Text,Microsoft YaHei,{fsize},&H00FFFFFF,&H00FFFFFF,&H00000000,"
        f"&H00000000,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,0,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines.append(header)

    def ev(s: float, e: float, sa: int, sb: int):
        if e - s <= 0.02:
            return
        ta = team_a[:20]
        tb = team_b[:20]
        s_a = str(sa)
        s_b = str(sb)

        th = fsize
        leading = max(6, int(fsize * 0.22))
        pad_outer = int(fsize * 0.6)
        col_name_w = int(fsize * 13)
        col_score_w = int(fsize * 4)
        cell_h = th + leading

        total_w = col_name_w + col_score_w + pad_outer * 2
        total_h = cell_h * 2 + pad_outer * 2

        if opts.position == "左上":
            board_x, board_y = mh, mv
        elif opts.position == "右上":
            board_x, board_y = width - total_w - mh, mv
        elif opts.position == "左下":
            board_x, board_y = mh, height - total_h - mv
        else:
            board_x, board_y = width - total_w - mh, height - total_h - mv

        t_a_name_x = board_x + pad_outer
        t_a_name_y = board_y + pad_outer
        t_a_score_x = board_x + pad_outer + col_name_w
        t_a_score_y = board_y + pad_outer

        t_b_name_x = board_x + pad_outer
        t_b_name_y = board_y + pad_outer + cell_h
        t_b_score_x = board_x + pad_outer + col_name_w
        t_b_score_y = board_y + pad_outer + cell_h

        # 底板占位，撑开BorderStyle=3矩形
        board_placeholder = (
            f"{{\\pos({board_x + total_w//2},{board_y + total_h//2})}}"
            f"{{\\fs1}}{{\\bord0}} "
        )
        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},SB,,0,0,0,,{board_placeholder}")

        sty_name = f"{{\\pos({t_a_name_x},{t_a_name_y})}}{{\\fnMicrosoft YaHei}}{{\\fs{fsize}}}{{\\1c&HFFFFFF}}{{\\bord0}}{{\\shad0}}{{\\b1}}"
        sty_sc_a = f"{{\\pos({t_a_score_x},{t_a_score_y})}}{{\\fnMicrosoft YaHei}}{{\\fs{fsize}}}{{\\1c&HFFFFFF}}{{\\bord0}}{{\\shad0}}{{\\b1}}{{\\an9}}"
        sty_name_b = f"{{\\pos({t_b_name_x},{t_b_name_y})}}{{\\fnMicrosoft YaHei}}{{\\fs{fsize}}}{{\\1c&HFFFFFF}}{{\\bord0}}{{\\shad0}}{{\\b1}}"
        sty_sc_b = f"{{\\pos({t_b_score_x},{t_b_score_y})}}{{\\fnMicrosoft YaHei}}{{\\fs{fsize}}}{{\\1c&HFFFFFF}}{{\\bord0}}{{\\shad0}}{{\\b1}}{{\\an9}}"

        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Text,,0,0,0,,{sty_name}{ta}")
        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Text,,0,0,0,,{sty_sc_a}{s_a}")
        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Text,,0,0,0,,{sty_name_b}{tb}")
        lines.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Text,,0,0,0,,{sty_sc_b}{s_b}")

    for s, e, sa, sb in timeline:
        ev(s, e, sa, sb)

    return "\n".join(lines)

_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")


def _escape_ass_filter_path(path: str) -> str:
    p = path.replace("\\", "/")
    p = re.sub(r"^([A-Za-z]):/", r"\1\\:/", p)
    return f"'{p}'"


def burn_subtitles(clean_video: str, out_video: str, ass_name: str, crf: int,
                   total_dur: float = 0.0, progress_cb=None,
                   cwd: str | None = None, ffmpeg: str | Path = FFMPEG_EXE) -> tuple[bool, str]:
    ass_filter_arg = _escape_ass_filter_path(ass_name)
    cmd = [
        str(ffmpeg), "-y", "-hide_banner",
        "-i", clean_video,
        "-vf", f"subtitles={ass_filter_arg}",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-movflags", "+faststart",
        out_video,
    ]

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        proc = subprocess.Popen(
            cmd, cwd=cwd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True, errors="replace",
            creationflags=creationflags,
        )
    except FileNotFoundError:
        return False, f"未找到 ffmpeg，预期路径：{ffmpeg}"

    tail = []
    for line in proc.stderr:
        line = line.strip()
        if line:
            tail.append(line)
            if len(tail) > 20:
                tail.pop(0)
        if progress_cb and total_dur > 0:
            m = _TIME_RE.search(line)
            if m:
                h, mi, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
                progress_cb(h * 3600 + mi * 60 + sec)

    code = proc.wait()
    if code != 0:
        return False, "烧录失败：" + (tail[-1] if tail else f"ffmpeg 退出码 {code}")
    return True, "烧录完成"


def generate_preview_image(video_path: str, ass_path: str, out_preview_img: str, ffmpeg: str | Path = FFMPEG_EXE) -> tuple[bool, str]:
    video_path = str(Path(video_path).resolve())
    ass_path = str(Path(ass_path).resolve())
    out_preview_img = str(Path(out_preview_img).resolve())

    ass_filter_arg = _escape_ass_filter_path(ass_path)

    cmd = [
        str(ffmpeg), "-y",
        "-i", video_path,
        "-vf", f"select=gte(n\\,0),subtitles={ass_filter_arg}",
        "-frames:v", "1",
        out_preview_img
    ]

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            creationflags=creationflags,
        )
        _, err = proc.communicate()
        if proc.returncode != 0:
            return False, f"预览图生成失败：{err.strip()[-120:]}"
        if not Path(out_preview_img).exists():
            return False, "预览文件未生成，可能视频前0帧均无效"
        return True, out_preview_img
    except FileNotFoundError:
        return False, f"ffmpeg不存在：{ffmpeg}"
