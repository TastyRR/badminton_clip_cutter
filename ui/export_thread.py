import os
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
