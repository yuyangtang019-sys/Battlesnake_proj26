# main.py — smarter Battlesnake
import random
import typing
from collections import deque

# ---------- Helpers ----------
Move = typing.Literal["up", "down", "left", "right"]
DIRS: dict[Move, tuple[int, int]] = {
    "up": (0, 1),
    "down": (0, -1),
    "left": (-1, 0),
    "right": (1, 0),
}

def add(a: dict, b: tuple[int, int]) -> dict:
    return {"x": a["x"] + b[0], "y": a["y"] + b[1]}

def manhattan(a: dict, b: dict) -> int:
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])

def in_bounds(pt: dict, w: int, h: int) -> bool:
    return 0 <= pt["x"] < w and 0 <= pt["y"] < h

def cells_equal(a: dict, b: dict) -> bool:
    return a["x"] == b["x"] and a["y"] == b["y"]

def build_occupied(game_state: typing.Dict) -> set[tuple[int, int]]:
    occ = set()
    # 占位：所有蛇身体（含自己）
    for s in game_state["board"]["snakes"]:
        for seg in s["body"]:
            occ.add((seg["x"], seg["y"]))
    return occ

def enemy_head_adjacent_cells(game_state: typing.Dict) -> set[tuple[int, int]]:
    """返回所有敌方头部下一步可能到达的格子（四邻域）"""
    danger = set()
    w, h = game_state["board"]["width"], game_state["board"]["height"]
    for s in game_state["board"]["snakes"]:
        if s["id"] == game_state["you"]["id"]:
            continue
        head = s["head"]
        for dx, dy in DIRS.values():
            nx, ny = head["x"] + dx, head["y"] + dy
            if 0 <= nx < w and 0 <= ny < h:
                danger.add((nx, ny))
    return danger

def flood_fill_area(start: dict, game_state: typing.Dict, max_steps: int = 64) -> int:
    """粗略估计从某点出发可达的空间大小，用于避免死胡同。"""
    w, h = game_state["board"]["width"], game_state["board"]["height"]
    occ = build_occupied(game_state).copy()

    # 自己尾巴在大多数回合会移动，允许把“当前尾巴”视作可暂时进入的格子（更进取）
    my = game_state["you"]
    tail = my["body"][-1]
    occ.discard((tail["x"], tail["y"]))

    q = deque()
    seen = set()
    q.append((start["x"], start["y"]))
    seen.add((start["x"], start["y"]))
    steps = 0
    while q and len(seen) < max_steps:
        x, y = q.popleft()
        for dx, dy in DIRS.values():
            nx, ny = x + dx, y + dy
            if not (0 <= nx < w and 0 <= ny < h):
                continue
            if (nx, ny) in seen:
                continue
            if (nx, ny) in occ:
                continue
            seen.add((nx, ny))
            q.append((nx, ny))
        steps += 1
        if steps > max_steps:
            break
    return len(seen)

def is_hazard(pt: dict, game_state: typing.Dict) -> bool:
    hazards = game_state["board"].get("hazards", [])
    return any(cells_equal(pt, hz) for hz in hazards)

# ---------- Battlesnake Handlers ----------
def info() -> typing.Dict:
    print("INFO")
    return {
        "apiversion": "1",
        "author": "your-name",   # TODO: 改成你的 Battlesnake 用户名
        "color": "#1b9aaa",
        "head": "pixel",
        "tail": "pixel",
    }

def start(game_state: typing.Dict):
    print("GAME START")

def end(game_state: typing.Dict):
    print("GAME OVER\n")

def move(game_state: typing.Dict) -> typing.Dict:
    me = game_state["you"]
    board = game_state["board"]
    w, h = board["width"], board["height"]

    head = me["head"]
    neck = me["body"][1]

    # 初始都安全；先禁用“后退”
    is_safe = {m: True for m in DIRS}
    if neck["x"] < head["x"]:
        is_safe["left"] = False
    elif neck["x"] > head["x"]:
        is_safe["right"] = False
    elif neck["y"] < head["y"]:
        is_safe["down"] = False
    elif neck["y"] > head["y"]:
        is_safe["up"] = False

    occupied = build_occupied(game_state)
    enemy_adj = enemy_head_adjacent_cells(game_state)
    my_len = len(me["body"])

    # 逐步过滤不安全移动
    candidates: list[Move] = []
    for m, ok in is_safe.items():
        if not ok:
            continue
        nxt = add(head, DIRS[m])

        # 1) 不出界
        if not in_bounds(nxt, w, h):
            continue

        # 2) 不撞任何身体（允许进入“当前自己的尾巴”以提高灵活性）
        tail = me["body"][-1]
        blocked = (nxt["x"], nxt["y"]) in occupied and not cells_equal(nxt, tail)
        if blocked:
            continue

        # 3) 简单正面相撞规避：避免走进“可能被对手头部抢占”的格子，
        #    特别是对手长度 >= 我方长度时风险更高
        if (nxt["x"], nxt["y"]) in enemy_adj:
            longer_threat = any(
                s["id"] != me["id"] and len(s["body"]) >= my_len
                for s in board["snakes"]
                if manhattan(s["head"], nxt) == 1
            )
            if longer_threat:
                continue

        candidates.append(m)

    # 如果没有任何候选，退而求其次：放宽对正面相撞的限制
    if not candidates:
        for m, ok in is_safe.items():
            if not ok:
                continue
            nxt = add(head, DIRS[m])
            if in_bounds(nxt, w, h) and (nxt["x"], nxt["y"]) not in occupied:
                candidates.append(m)

    if not candidates:
        # 实在没路，只能随机保命一搏
        print(f"MOVE {game_state['turn']}: no safe moves, yolo down")
        return {"move": "down"}

    # 评分：综合食物、空间、危险区等
    food = board.get("food", [])
    need_food = (me["health"] <= 35) or (len(food) > 0 and len(me["body"]) <= 3)

    def score(move_dir: Move) -> float:
        nxt = add(head, DIRS[move_dir])

        # 基础分：可生存空间越大越好（避免走进死胡同）
        space = flood_fill_area(nxt, game_state, max_steps=96)
        s = space * 1.0

        # 食物启发：需要回血时更偏向离最近食物近的方向
        if food:
            dmin = min(manhattan(nxt, f) for f in food)
            if need_food:
                s += 10.0 / (dmin + 1)
            else:
                s += 3.0 / (dmin + 1)

        # 危险区惩罚（除非血量很低）
        if is_hazard(nxt, game_state):
            s -= 8.0 if me["health"] > 25 else 2.0

        # 把“可能与敌头贴脸”略微降分（非致命但不优先）
        if (nxt["x"], nxt["y"]) in enemy_adj:
            s -= 2.0

        return s

    # 从候选中选择得分最高的
    best_move = max(candidates, key=score)

    print(f"MOVE {game_state['turn']}: {best_move}")
    return {"move": best_move}


# Start server when `python main.py` is run
if __name__ == "__main__":
    from server import run_server  # server.py 提供了 Flask 路由封装
    run_server({"info": info, "start": start, "move": move, "end": end})
