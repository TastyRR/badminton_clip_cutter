import subprocess
from collections.abc import Callable, Sequence


def video_encoder_args(encoder: str, quality: int) -> list[str]:
    if encoder == "h264_nvenc":
        if quality <= 0:
            return ["-c:v", encoder, "-preset", "p7", "-tune", "lossless", "-qp", "0"]
        return [
            "-c:v", encoder, "-preset", "p5", "-rc", "vbr",
            "-cq", str(quality), "-b:v", "0",
        ]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", str(quality)]


def run_ffmpeg_with_video_encoder_fallback(
    command_factory: Callable[[str], Sequence[str]],
    line_callback: Callable[[str], None] | None = None,
    creationflags: int = 0,
) -> tuple[bool, str, str]:
    failures = []

    for encoder in ("h264_nvenc", "libx264"):
        tail = []
        popen_options = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.PIPE,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
        }
        if creationflags:
            popen_options["creationflags"] = creationflags

        try:
            proc = subprocess.Popen(list(command_factory(encoder)), **popen_options)
        except OSError as exc:
            failures.append(f"{encoder}: {exc}")
            continue

        for line in proc.stderr:
            if line.strip():
                tail.append(line.strip())
                if len(tail) > 20:
                    tail.pop(0)
            if line_callback is not None:
                line_callback(line)

        return_code = proc.wait()
        if return_code == 0:
            return True, encoder, "\n".join(failures)

        error = "\n".join(tail) or f"ffmpeg exit code {return_code}"
        failures.append(f"{encoder}: {error}")

    return False, "libx264", "\n".join(failures)