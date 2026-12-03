import subprocess
import tempfile
import re
from pathlib import Path
from typing import List, Tuple
from models.match import MatchInfo, Round

BASE_DIR = Path(__file__).parent.parent
FFMPEG_EXE = BASE_DIR / "bin" / "ffmpeg.exe"

class ClipService:
    def __init__(self, match: MatchInfo):
        self.match = match
        self.rounds: List[Round] = match.rounds
        self.src_video = Path(match.video_path)

    def is_video_valid(self) -> bool:
        return self.src_video.exists()

    def get_total_valid_duration(self) -> float:
        total = 0.0
        for r in self.rounds:
            dur = r.end_ts - r.serve_ts
            if dur > 0:
                total += dur
        return total

    def get_source_bitrate(self) -> int:
        if not self.src_video.exists():
            return 0
        cmd = [
            FFMPEG_EXE,
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=bit_rate",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(self.src_video)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        try:
            return int(res.stdout.strip())
        except Exception:
            return 0

    def estimate_file_size(self, stream_copy: bool, target_bitrate: int = 0) -> float:
        total_dur = self.get_total_valid_duration()
        if total_dur <= 0:
            return 0
        if stream_copy:
            br = self.get_source_bitrate()
            if br <= 0:
                br = target_bitrate
        else:
            br = target_bitrate
        if br <= 0:
            return 0
        # 字节 = 比特率 * 时长 / 8
        return (br * total_dur) / 8.0

    def _cut_single_segment(self, out_path: str, start: float, end: float, stream_copy: bool, crf: int = 23):
        duration = end - start
        cmd = [
            FFMPEG_EXE,
            "-y",
            "-ss", f"{start:.3f}",
            "-t", f"{duration:.3f}",
            "-i", str(self.src_video),
        ]
        if stream_copy:
            cmd += ["-c", "copy"]
        else:
            cmd += ["-c:v", "libx264", "-crf", f"{crf}", "-c:a", "aac"]
        cmd.append(out_path)
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"切片失败：{p.stderr}")

    @staticmethod
    def _parse_ffmpeg_time_line(line: str) -> float | None:
        pat = re.compile(r"time=(\d+):(\d+):(\d+)\.(\d+)")
        m = pat.search(line)
        if not m:
            return None
        h, mi, sec, ms = map(int, m.groups())
        return h * 3600 + mi * 60 + sec + ms / 1000

    # def render(self, output_path: str, stream_copy: bool = True, crf: int = 23) -> Tuple[bool, str]:
    #     if not self.src_video.exists():
    #         return False, f"源视频不存在：{self.src_video}"

    #     valid_rounds = [r for r in self.rounds if (r.end_ts - r.serve_ts) > 0.1]
    #     if len(valid_rounds) == 0:
    #         return False, "没有有效剪辑片段"

    #     with tempfile.TemporaryDirectory() as tmp_dir:
    #         tmp_dir = Path(tmp_dir)
    #         seg_files = []
    #         for idx, r in enumerate(valid_rounds):
    #             seg_path = str(tmp_dir / f"seg_{idx}.ts")
    #             self._cut_single_segment(seg_path, r.serve_ts, r.end_ts, stream_copy, crf)
    #             seg_files.append(seg_path)

    #         concat_txt = tmp_dir / "concat.txt"
    #         with open(concat_txt, "w", encoding="utf-8") as f:
    #             for fp in seg_files:
    #                 f.write(f"file '{fp}'\n")

    #         concat_cmd = [
    #             FFMPEG_EXE,
    #             "-y",
    #             "-f", "concat",
    #             "-safe", "0",
    #             "-i", str(concat_txt),
    #         ]
    #         if stream_copy:
    #             concat_cmd += ["-c", "copy"]
    #         else:
    #             concat_cmd += ["-c:v", "libx264", "-crf", f"{crf}", "-c:a", "aac"]
    #         concat_cmd.append(output_path)

    #         proc = subprocess.run(concat_cmd, capture_output=True, text=True)
    #         if proc.returncode != 0:
    #             return False, f"合并失败：{proc.stderr}"

    #     return True, f"渲染完成，输出：{output_path}"

    def render_with_progress(self, output_path: str, stream_copy: bool = True, crf: int = 23,
                             total_dur: float = 0, progress_callback=None) -> Tuple[bool, str]:
        """GUI专用 流式读取ffmpeg stderr 支持进度回调"""
        if not self.src_video.exists():
            return False, f"源视频不存在：{self.src_video}"

        valid_rounds = [r for r in self.rounds if (r.end_ts - r.serve_ts) > 0.1]
        if len(valid_rounds) == 0:
            return False, "没有有效剪辑片段"

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_dir = Path(tmp_dir)
            seg_files = []
            for idx, r in enumerate(valid_rounds):
                seg_path = str(tmp_dir / f"seg_{idx}.ts")
                self._cut_single_segment(seg_path, r.serve_ts, r.end_ts, stream_copy, crf)
                seg_files.append(seg_path)

            concat_txt = tmp_dir / "concat.txt"
            with open(concat_txt, "w", encoding="utf-8") as f:
                for fp in seg_files:
                    f.write(f"file '{fp}'\n")

            concat_cmd = [
                FFMPEG_EXE,
                "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_txt),
            ]
            if stream_copy:
                concat_cmd += ["-c", "copy"]
            else:
                concat_cmd += ["-c:v", "libx264", "-crf", f"{crf}", "-c:a", "aac"]
            concat_cmd.append(output_path)

            proc = subprocess.Popen(
                concat_cmd,
                stderr=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            # 逐行读取stderr，回调进度
            for line in proc.stderr:
                if progress_callback is not None:
                    t = self._parse_ffmpeg_time_line(line)
                    if t is not None:
                        progress_callback(t)
            ret = proc.wait()
            if ret != 0:
                return False, f"合并失败, ffmpeg返回码: {ret}", []

        return True, f"渲染完成，输出：{output_path}"

    def burn_scoreboard(self, src_video: str, output_path: str, png_path: str,
                        overlay_x: int = 10, overlay_y: int = 10,
                        crf: int = 23, progress_callback=None) -> Tuple[bool, str]:
        """
        给已拼接好的视频叠加记分牌png overlay
        强制重编码，不支持stream copy
        """
        cmd = [
            FFMPEG_EXE,
            "-y",
            "-i", src_video,
            "-i", png_path,
            "-filter_complex", f"[0:v][1:v]overlay={overlay_x}:{overlay_y}[outv]",
            "-map", "[outv]",
            "-map", "0:a?",
            "-c:v", "libx264", "-crf", f"{crf}",
            "-c:a", "aac",
            output_path
        ]
        if progress_callback is None:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if proc.returncode != 0:
                return False, f"记分牌烧录失败：{proc.stderr}"
            return True, f"记分牌烧录完成：{output_path}"
        else:
            proc = subprocess.Popen(
                cmd,
                stderr=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            for line in proc.stderr:
                t = self._parse_ffmpeg_time_line(line)
                if t is not None:
                    progress_callback(t)
            ret = proc.wait()
            if ret != 0:
                return False, f"记分牌烧录失败, ffmpeg返回码: {ret}"
            return True, f"记分牌烧录完成：{output_path}"
