from datetime import date
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Literal

MarkType = Literal["serve", "score_a", "score_b"]

class Mark(BaseModel):
    """单条标记:发球 / 主队得分 / 客队得分"""
    mark_id: int
    ts: float = Field(description="时间戳,单位秒")
    mark_type: MarkType

class Round(BaseModel):
    """配对成功的回合:发球 + 对应死球得分"""
    round_id: int
    serve_ts: float
    end_ts: float
    winner: Literal["A", "B"]
    score_a: int
    score_b: int

class MatchInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_a_name: str
    team_b_name: str
    video_path: str
    match_date: date = Field(default_factory=date.today)
    marks: List[Mark] = []
    rounds: List[Round] = []
    current_score_a: int = 0
    current_score_b: int = 0

    def save(self, filepath: str):
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(self.model_dump_json(indent=2))

    @staticmethod
    def load(filepath: str) -> "MatchInfo":
        with open(filepath, "r", encoding="utf-8") as f:
            return MatchInfo.model_validate_json(f.read())
