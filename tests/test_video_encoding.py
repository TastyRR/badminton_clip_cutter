from services.video_encoding import run_ffmpeg_with_video_encoder_fallback, video_encoder_args


def test_nvenc_uses_constant_quality_vbr_args():
    args = video_encoder_args("h264_nvenc", 18)

    assert args == ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0"]


def test_lossless_nvenc_uses_lossless_mode():
    args = video_encoder_args("h264_nvenc", 0)

    assert "-tune" in args
    assert "lossless" in args
    assert "-qp" in args


def test_failed_nvenc_retries_with_libx264(mocker):
    failed_process = mocker.Mock()
    failed_process.stderr = iter(["Error initializing output stream\n"])
    failed_process.wait.return_value = 1
    successful_process = mocker.Mock()
    successful_process.stderr = iter(["frame=30 time=00:00:01.00\n"])
    successful_process.wait.return_value = 0
    popen = mocker.patch(
        "services.video_encoding.subprocess.Popen",
        side_effect=[failed_process, successful_process],
    )
    commands = []

    def build_command(encoder):
        command = ["ffmpeg", *video_encoder_args(encoder, 23), "out.mp4"]
        commands.append(command)
        return command

    ok, encoder, detail = run_ffmpeg_with_video_encoder_fallback(build_command)

    assert ok is True
    assert encoder == "libx264"
    assert "h264_nvenc" in detail
    assert "h264_nvenc" in commands[0]
    assert "libx264" in commands[1]
    assert popen.call_count == 2