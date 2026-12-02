from models.match import MatchInfo
from services.match_service import MatchService

def main():
    match = MatchInfo(
        team_a_name="红队",
        team_b_name="蓝队",
        video_path=r"./test/test.mp4"
    )
    svc = MatchService(match)
    print("M0 调试CLI,指令:s=serve, a=score_a, b=score_b, u=undo, save, exit")
    while True:
        cmd = input("> ").strip()
        if cmd == "exit":
            break
        if cmd == "save":
            match.save(r"./test/test.match.json")
            print(r"saved to ./test/test.match.json")
            continue
        if cmd == "u":
            ok, msg = svc.undo_last_mark()
            print(msg)
            continue
        if cmd in ("s","a","b"):
            ts = float(input("输入时间戳(秒): "))
            mtype = {"s":"serve","a":"score_a","b":"score_b"}[cmd]
            ok, msg = svc.add_mark(mtype, ts)
            print(f"{ok=} {msg}")
            print(f"当前比分 {match.current_score_a}:{match.current_score_b}")
            print(f"回合列表:{match.rounds}")

if __name__ == "__main__":
    main()
