import os
import re
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from services.video_encoding import run_ffmpeg_with_video_encoder_fallback, video_encoder_args

BASE_DIR = Path(__file__).parent.parent
FFMPEG_EXE = BASE_DIR / "bin" / "ffmpeg.exe"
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


def draw_scoreboard_png(
    out_png: Path,
    width: int, height: int,
    opts: ScoreboardOptions,
    team_a: str, team_b: str,
    sa: int, sb: int
):
    """绘制单张比分牌PNG, 透明底, 半透明黑底板+白色文字"""
    base_fsize = int(height * 0.042)
    fsize = max(16, int(base_fsize * opts.scale))
    mh = 20
    mv = 20
    pad_outer = int(fsize * 0.6)

    try:
        font = ImageFont.truetype("msyh.ttc", fsize)
    except Exception:
        try:
            font = ImageFont.truetype("simhei.ttf", fsize)
        except Exception:
            font = ImageFont.load_default(size=fsize)

    def get_text_size(text, font):
        bbox = font.getbbox(text)
        return bbox[2] - bbox[0]

    pad_inner = get_text_size("中", font)

    # 先裁剪队名, 再测量宽度, 保证测量和绘制文字一致
    ta = team_a[:20]
    tb = team_b[:20]
    ta_w = get_text_size(ta, font)
    tb_w = get_text_size(tb, font)
    col_name_w = max(ta_w, tb_w)

    col_score_w = max(get_text_size("00", font), get_text_size(str(sa), font), get_text_size(str(sb), font))
    # 和前端预览对齐的单元格高度
    cell_h = max(fsize + 16, int(fsize * 1.7))

    # 总宽度 = 左右外padding + 队名列 + 中间内间距 + 分数列
    total_w = col_name_w + pad_inner + col_score_w + pad_outer * 2
    total_h = cell_h * 2 + pad_outer * 2

    # 计算底板位置
    if opts.position == "左上":
        board_x, board_y = mh, mv
    elif opts.position == "右上":
        board_x, board_y = width - total_w - mh, mv
    elif opts.position == "左下":
        board_x, board_y = mh, height - total_h - mv
    else:
        board_x, board_y = width - total_w - mh, height - total_h - mv

    alpha = int(round(255 * (opts.opacity / 100.0)))
    # 画布: 只需要比分牌区域大小, 透明背景
    im = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)

    # 半透明黑底板
    draw.rectangle([0, 0, total_w, total_h], fill=(0, 0, 0, alpha))

    def put_text(px, py, text, align_right=False):
        if align_right:
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            draw.text((px - tw, py), text, font=font, fill=(255,255,255,255))
        else:
            draw.text((px, py), text, font=font, fill=(255,255,255,255))

    # A队
    put_text(pad_outer, pad_outer, ta)
    score_right = pad_outer + col_name_w + pad_inner + col_score_w
    put_text(score_right, pad_outer, str(sa), align_right=True)
    # B队
    put_text(pad_outer, pad_outer + cell_h, tb)
    put_text(score_right, pad_outer + cell_h, str(sb), align_right=True)

    im.save(out_png, "PNG")
    return (board_x, board_y, total_w, total_h)



def build_overlay_filter(
        match, 
        opts: ScoreboardOptions, 
        width: int, 
        height: int, 
        team_a: str, 
        team_b: str,
        tmp_dir: Path,
) -> tuple[str, list[Path]]:
    """
    单链overlay: 仅在比分变更点生成新记分牌图片, 新图覆盖旧图, 持续到视频末尾
    时序规则:
    1. [0.0, round0.end_ts): 第一个回合开局比分
    2. [roundN.end_ts, roundN+1.end_ts): roundN结束后的比分
    3. [last_round.end_ts, total_dur]: 持续保持到视频结束
    4. 最后一张图持续到视频结束
    """
    valid_rounds = [r for r in match.rounds if r.end_ts - r.serve_ts > 0.1]
    if not valid_rounds:
        # 无回合: 一张图全程0:0
        png_path = tmp_dir / f"{uuid.uuid4().hex}.png"
        draw_scoreboard_png(png_path, width, height, opts, team_a, team_b, 0, 0)
        return f"[0:v][1:v]overlay=x=0:y=0:enable='gte(t,0)'[ov]", [png_path]

    png_list = []
    fc_parts = []
    prev_label = "[0:v]"

    # 1. 收集所有变更时间点 + 对应要显示的比分
    change_points = []
    first_round = valid_rounds[0]
    # 使用[ 第一个回合发球前的开局比分]
    if match.rounds[0].winner == "A":
        change_points.append( (0.0, first_round.score_a - 1, first_round.score_b) )
    else:
        change_points.append( (0.0, first_round.score_a, first_round.score_b - 1) )

    # 遍历所有回合: 每个回合结束时间点, 生成新比分快照
    ts = 0.0
    for r in valid_rounds:
        ts += r.end_ts - r.serve_ts
        sa = r.score_a
        sb = r.score_b
        change_points.append((ts, sa, sb))
        # print(f"DEBUG: change point ts={ts:.3f}, score={sa}:{sb}")

    # 2. 逐个生成图片 + 构建overlay链
    for ts, sa, sb in change_points:
        png_path = tmp_dir / f"{uuid.uuid4().hex}.png"
        bx, by, _, _ = draw_scoreboard_png(png_path, width, height, opts, team_a, team_b, sa, sb)
        png_list.append(png_path)
        new_label = f"[ov{len(fc_parts)}]"
        # 核心: gte(t, ts) 从该时间点之后一直生效, 后面的overlay覆盖前面
        enable_expr = f"enable='gte(t\\,{ts:.3f})'"
        fc_parts.append(f"{prev_label}[{len(png_list)}:v]overlay=x={bx}:y={by}:{enable_expr}{new_label}")
        prev_label = new_label

    fc = ";".join(fc_parts)
    return fc, png_list


_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")


def burn_subtitles(clean_video: str, out_video: str, ass_name: str, crf: int,
                   total_dur: float = 0.0, progress_cb=None,
                   cwd: str | None = None, ffmpeg: str | Path = FFMPEG_EXE) -> tuple[bool, str]:
    """
    B分支: ass_name 仅兼容占位, 实际走overlay
    """
    return False, "本函数仅为接口占位, B分支需要上层先调用 build_overlay_filter"


# ========== 新版烧录入口 ==========
def burn_overlay_video(
    clean_video: str,
    out_video: str,
    match,
    total_dur: float,
    opts: ScoreboardOptions,
    width: int, height: int,
    team_a: str, team_b: str,
    crf: int,
    progress_cb=None,
    cwd: str | None = None,
    ffmpeg: str | Path = FFMPEG_EXE
) -> tuple[bool, str]:
    """
    第二阶段: 对已经拼接完成的干净视频, 烧录动态切换比分牌
    clean_video: 来自ClipService.render_with_progress(stream_copy=True)输出
    """
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def on_progress_line(line: str):
        if progress_cb and total_dur > 0:
            m = _TIME_RE.search(line)
            if m:
                h, mi, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
                progress_cb(h * 3600 + mi * 60 + sec)

    with tempfile.TemporaryDirectory(prefix="badminton-scoreboard-") as tmp:
        fc, png_list = build_overlay_filter(match, opts, width, height, team_a, team_b, Path(tmp))
        if not png_list:
            return False, "没有生成任何比分牌图层"

        last_segment = fc.split(";")[-1]
        last_tag = "[" + last_segment.split("[")[-1]

        def build_command(encoder: str) -> list[str]:
            cmd = [str(ffmpeg), "-y", "-hide_banner", "-i", clean_video]
            for png_path in png_list:
                cmd.extend(["-i", str(png_path)])
            cmd += ["-filter_complex", fc, "-map", last_tag, "-map", "0:a?"]
            cmd += video_encoder_args(encoder, crf)
            cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", out_video]
            return cmd

        ok, encoder, detail = run_ffmpeg_with_video_encoder_fallback(
            build_command,
            line_callback=on_progress_line,
            creationflags=creationflags,
        )

    if not ok:
        return False, f"烧录失败: {detail}"
    if encoder == "libx264":
        return True, "烧录完成( NVENC不可用, 已回退CPU编码) "
    return True, "烧录完成( NVIDIA NVENC) "


def generate_preview_image(video_path: str, ass_path: str, out_preview_img: str,
                          match, opts: ScoreboardOptions, width:int, height:int, total_dur:float, team_a:str, team_b:str,
                          ffmpeg: str | Path = FFMPEG_EXE) -> tuple[bool, str]:
    """B分支预览: 直接绘制当前0时刻比分PNG, overlay到3s帧, 不再走subtitles"""
    # 取第一段比分
    timeline = []
    for r in match.rounds:
        timeline.append((r.serve_ts, r.end_ts, r.score_a, r.score_b))
    if not timeline:
        s0, e0, sa0, sb0 = 0.0, total_dur, 0,0
    else:
        s0, e0, sa0, sb0 = timeline[0]

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        with tempfile.TemporaryDirectory(prefix="badminton-preview-") as tmp:
            png_tmp = Path(tmp) / "scoreboard.png"
            bx, by, _, _ = draw_scoreboard_png(png_tmp, width, height, opts, team_a, team_b, sa0, sb0)
            cmd = [
                str(ffmpeg), "-y",
                "-i", video_path,
                "-i", str(png_tmp),
                "-filter_complex", f"[0:v][1:v]overlay=x={bx}:y={by},select=gte(t\\,3)",
                "-frames:v", "1",
                out_preview_img
            ]
            proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", creationflags=creationflags)
            _, err = proc.communicate()
            if proc.returncode != 0:
                return False, f"预览图生成失败: {err.strip()[-120:]}"
            if not Path(out_preview_img).exists():
                return False, "预览文件未生成"
            return True, out_preview_img
    except OSError as exc:
        return False, f"预览图生成失败: {exc}"
