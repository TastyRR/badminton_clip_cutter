from models.match import MatchInfo, Round


def format_mmss(milliseconds: int) -> str:
    seconds = max(0, milliseconds // 1000)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def create_single_round_match(match: MatchInfo, round_info: Round) -> MatchInfo:
    return match.model_copy(update={"rounds": [round_info]})


def get_preview_scores(round_info: Round, ended: bool) -> tuple[int, int]:
    if ended:
        return round_info.score_a, round_info.score_b
    if round_info.winner == "A":
        return max(0, round_info.score_a - 1), round_info.score_b
    return round_info.score_a, max(0, round_info.score_b - 1)
