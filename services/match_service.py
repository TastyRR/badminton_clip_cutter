from typing import Tuple, Optional
from models.match import MatchInfo, Mark, MarkType, Round

class MatchService:
    def __init__(self, match: MatchInfo):
        self.match = match

    def add_mark(self, mark_type: MarkType, ts: float) -> Tuple[bool, str]:
        """
        添加标记,自动校验顺序, 自动配对回合, 更新比分
        返回 (ok, msg)
        """
        marks = self.match.marks
        # 校验:时间戳不能小于上一条标记(防止回退视频乱序)
        if marks and ts < marks[-1].ts:
            return False, "警告:时间戳小于上一条标记,不允许添加"

        # 校验规则
        if mark_type == "serve":
            # 不能连续发球
            if marks and marks[-1].mark_type == "serve":
                return False, "非法标记:上一条已经是发球,不能连续发球"
        elif mark_type in ("score_a", "score_b"):
            # 得分必须前面有未配对的发球
            if not marks:
                return False, "非法标记:没有前置发球标记,无法记录得分"
            if marks[-1].mark_type != "serve":
                return False, "非法标记:上一条不是发球,不能直接标记得分"

        new_mark_id = len(marks) + 1
        new_mark = Mark(mark_id=new_mark_id, ts=ts, mark_type=mark_type)
        marks.append(new_mark)

        # 如果是得分标记,立即配对生成回合,更新比分
        if mark_type in ("score_a", "score_b"):
            serve_mark = marks[-2]
            assert serve_mark.mark_type == "serve"
            winner = "A" if mark_type == "score_a" else "B"
            if winner == "A":
                self.match.current_score_a += 1
            else:
                self.match.current_score_b += 1

            round_id = len(self.match.rounds) + 1
            new_round = Round(
                round_id=round_id,
                serve_ts=serve_mark.ts,
                end_ts=ts,
                winner=winner,
                score_a=self.match.current_score_a,
                score_b=self.match.current_score_b
            )
            self.match.rounds.append(new_round)

        return True, "标记添加成功"

    def undo_last_mark(self) -> Tuple[bool, str]:
        """撤销最后一条标记,回滚回合, 回滚比分"""
        marks = self.match.marks
        if not marks:
            return False, "无标记可撤销"

        last_mark = marks.pop()
        # 如果最后一条是得分标记,需要删掉对应的回合,回滚比分
        if last_mark.mark_type in ("score_a", "score_b"):
            if self.match.rounds:
                self.match.rounds.pop()
            if last_mark.mark_type == "score_a":
                self.match.current_score_a -= 1
            else:
                self.match.current_score_b -= 1
        return True, "已撤销最后一条标记, 当前比分 {}:{}".format(self.match.current_score_a, self.match.current_score_b)

    def get_unpaired_marks(self) -> list[Mark]:
        """获取未配对的孤立标记(只有发球,后面没有得分)"""
        unpaired: list[Mark] = []
        for m in self.match.marks:
            if m.mark_type == "serve":
                # 查找这个发球有没有被配对
                paired = any(r.serve_ts == m.ts for r in self.match.rounds)
                if not paired:
                    unpaired.append(m)
        return unpaired
