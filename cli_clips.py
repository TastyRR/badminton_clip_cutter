from models.match import MatchInfo
from services.match_service import MatchService
from services.clip_service import ClipService

def main():
    match = MatchInfo(team_a_name="主队", team_b_name="客队", video_path=r"./test/test.mp4")
    svc = MatchService(match)
    clip_svc = ClipService(match)

    while True:
        cmd = input("> ").strip()
        if cmd == "exit":
            break
        if cmd == "load":
            fp = input("json文件路径:")
            match = MatchInfo.load(fp)
            svc = MatchService(match)
            clip_svc = ClipService(match)
            print(f"已加载，视频路径:{match.video_path}")
            continue
        if cmd == "render":
            out = input("输出mp4路径:")
            mode = input("快速流复制 y/n (y=stream copy):")
            sc = mode.lower() == "y"
            ok, msg = clip_svc.render(out, stream_copy=sc)
            print(msg)
            continue
        if cmd == "save":
            fp = input("保存json路径:")
            match.dump(fp)
            print("保存成功")
            continue
        print("支持命令:load / save / render / exit")

if __name__ == "__main__":
    main()
