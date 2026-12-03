import subprocess
import re
from pathlib import Path
from typing import List, Tuple
from models.match import MatchInfo, Round
from services.video_encoding import run_ffmpeg_with_video_encoder_fallback, video_encoder_args

BASE_DIR = Path(__file__).parent.parent
FFMPEG_EXE = BASE_DIR / "bin" / "ffmpeg.exe"

class ClipService:
    MIN_ROUND_DURATION = 0.1

    def __init__(self, match: MatchInfo):
        self.match = match
        self.rounds: List[Round] = match.rounds
        self.src_video = Path(match.video_path)

    def is_video_valid(self) -> bool:
        return self.src_video.exists()

    def get_total_valid_duration(self) -> float:
        return sum(r.end_ts - r.serve_ts for r in self.get_valid_rounds())

    def get_valid_rounds(self) -> List[Round]:
        return [r for r in self.rounds if r.end_ts - r.serve_ts > self.MIN_ROUND_DURATION]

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

    def _has_audio_stream(self) -> bool:
        ffprobe = FFMPEG_EXE.with_name("ffprobe.exe")
        proc = subprocess.run(
            [
                str(ffprobe), "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=index", "-of", "csv=p=0",
                str(self.src_video),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "无法检查源视频音轨")
        return bool(proc.stdout.strip())

    def _build_filter_complex(self, rounds: List[Round], has_audio: bool) -> str:
        count = len(rounds)
        parts = []
        if count > 1:
            parts.append(f"[0:v:0]split={count}" + "".join(f"[vsrc{i}]" for i in range(count)))
            if has_audio:
                parts.append(f"[0:a:0]asplit={count}" + "".join(f"[asrc{i}]" for i in range(count)))

        concat_inputs = []
        for i, round_info in enumerate(rounds):
            video_input = f"[vsrc{i}]" if count > 1 else "[0:v:0]"
            parts.append(
                f"{video_input}trim=start={round_info.serve_ts:.6f}:end={round_info.end_ts:.6f},"
                f"setpts=PTS-STARTPTS[v{i}]"
            )
            concat_inputs.append(f"[v{i}]")

            if has_audio:
                audio_input = f"[asrc{i}]" if count > 1 else "[0:a:0]"
                parts.append(
                    f"{audio_input}atrim=start={round_info.serve_ts:.6f}:end={round_info.end_ts:.6f},"
                    f"asetpts=PTS-STARTPTS[a{i}]"
                )
                concat_inputs.append(f"[a{i}]")

        audio_count = 1 if has_audio else 0
        outputs = "[outv][outa]" if has_audio else "[outv]"
        parts.append(
            f"{''.join(concat_inputs)}concat=n={count}:v=1:a={audio_count}{outputs}"
        )
        return ";".join(parts)

    def _build_render_command(
        self, output_path: str, rounds: List[Round], crf: int, encoder: str
    ) -> List[str]:
        has_audio = self._has_audio_stream()
        cmd = [
            str(FFMPEG_EXE), "-y", "-hide_banner", "-i", str(self.src_video),
            "-filter_complex", self._build_filter_complex(rounds, has_audio),
            "-map", "[outv]",
        ]
        if has_audio:
            cmd += ["-map", "[outa]", "-c:a", "aac"]
        cmd += video_encoder_args(encoder, crf) + [
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path,
        ]
        return cmd

    def _run_render(
        self, output_path: str, rounds: List[Round], crf: int,
        progress_callback=None,
    ) -> tuple[bool, str, str]:
        return run_ffmpeg_with_video_encoder_fallback(
            lambda encoder: self._build_render_command(output_path, rounds, crf, encoder),
            line_callback=(
                lambda line: progress_callback(self._parse_ffmpeg_time_line(line))
                if progress_callback is not None and self._parse_ffmpeg_time_line(line) is not None
                else None
            ),
        )

    @staticmethod
    def _parse_ffmpeg_time_line(line: str) -> float | None:
        pat = re.compile(r"time=(\d+):(\d+):(\d+)\.(\d+)")
        m = pat.search(line)
        if not m:
            return None
        h, mi, sec, ms = map(int, m.groups())
        return h * 3600 + mi * 60 + sec + ms / 1000

    def render(self, output_path: str, stream_copy: bool = True, crf: int = 23) -> Tuple[bool, str]:
        """Render frame-accurate trimmed segments; filter output always requires re-encoding."""
        if not self.src_video.exists():
            return False, f"源视频不存在: {self.src_video}"

        valid_rounds = self.get_valid_rounds()
        if not valid_rounds:
            return False, "没有有效剪辑片段"

        try:
            ok, encoder, detail = self._run_render(output_path, valid_rounds, crf)
        except (OSError, RuntimeError) as exc:
            return False, f"剪辑失败: {exc}"
        if not ok:
            return False, f"剪辑失败: {detail}"
        fallback_note = "( NVENC不可用, 已回退CPU编码) " if encoder == "libx264" else "( NVIDIA NVENC) "
        return True, f"渲染完成{fallback_note}, 输出: {output_path}"

    def render_with_progress(self, output_path: str, stream_copy: bool = True, crf: int = 23,
                             total_dur: float = 0, progress_callback=None) -> Tuple[bool, str]:
        """Render filtered segments with progress; stream_copy remains only for API compatibility."""
        if not self.src_video.exists():
            return False, f"源视频不存在: {self.src_video}"

        valid_rounds = self.get_valid_rounds()
        if not valid_rounds:
            return False, "没有有效剪辑片段"

        try:
            ok, encoder, detail = self._run_render(
                output_path, valid_rounds, crf, progress_callback
            )
        except (OSError, RuntimeError) as exc:
            return False, f"剪辑失败: {exc}"
        if not ok:
            return False, f"剪辑失败: {detail}"
        fallback_note = "( NVENC不可用, 已回退CPU编码) " if encoder == "libx264" else "( NVIDIA NVENC) "
        return True, f"渲染完成{fallback_note}, 输出: {output_path}"

    def burn_scoreboard(self, src_video: str, output_path: str, png_path: str,
                        overlay_x: int = 10, overlay_y: int = 10,
                        crf: int = 23, progress_callback=None) -> Tuple[bool, str]:
        """
        给已拼接好的视频叠加记分牌png overlay
        强制重编码, 不支持stream copy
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
                return False, f"记分牌烧录失败: {proc.stderr}"
            return True, f"记分牌烧录完成: {output_path}"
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
            return True, f"记分牌烧录完成: {output_path}"
