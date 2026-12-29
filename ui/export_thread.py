import os
import tempfile
from pathlib import Path
from PySide6.QtCore import QThread, Signal
from services.scoreboard import QUALITY_CRF, burn_overlay_video, probe_size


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
        output = Path(self.out_path).absolute()
        source = self.clip_svc.src_video
        crf = QUALITY_CRF.get(self.opts.quality, 23)
        try:
            if (output.resolve() == source.resolve()
                    or (output.exists() and source.exists() and os.path.samefile(output, source))):
                self.finished_signal.emit(False, "导出失败: 输出路径不能与源视频相同")
                return

            with tempfile.TemporaryDirectory(prefix=".badminton-export-", dir=str(output.parent)) as tmp:
                temp_output = str(Path(tmp) / "output.mp4")
                if not self.opts.enabled:
                    ok, msg = self.clip_svc.render_with_progress(
                        temp_output, False, crf,
                        total_dur=self.total,
                        progress_callback=lambda c: self._emit(100.0 * c / self.total, c)
                    )
                else:
                    clean_path = str(Path(tmp) / "clean.mp4")
                    ok, msg = self.clip_svc.render_with_progress(
                        clean_path, False, min(crf, 18),
                        total_dur=self.total,
                        progress_callback=self._p1
                    )
                    if ok:
                        w, h = probe_size(clean_path)
                        ok, msg = burn_overlay_video(
                            clean_video=clean_path,
                            out_video=temp_output,
                            match=self.match,
                            total_dur=self.total,
                            opts=self.opts,
                            width=w,
                            height=h,
                            team_a=self.team_a,
                            team_b=self.team_b,
                            crf=crf,
                            progress_cb=self._p2,
                            cwd=str(output.parent),
                        )
                if ok:
                    os.replace(temp_output, output)
                    msg = msg.replace(temp_output, str(output))

            self.finished_signal.emit(ok, msg if ok else f"导出失败: {msg}")

        except Exception as e:
            self.finished_signal.emit(False, f"异常: {str(e)}")
