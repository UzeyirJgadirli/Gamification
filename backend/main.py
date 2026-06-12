import uuid
import random
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pathlib import Path
from typing import Optional

from poker import PokerRoom, VARIANTS

app = FastAPI(title="AcePoker")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

rooms: dict[str, PokerRoom] = {}
connections: dict[str, dict[str, WebSocket]] = {}

FRONTEND = Path(__file__).parent.parent / "frontend"


class CreateRoom(BaseModel):
    name: str
    variant: str = "holdem"
    small_blind: int = 10
    buy_in: int = 1000
    password: Optional[str] = None


class JoinRoom(BaseModel):
    player_name: str
    password: Optional[str] = None


class QuickMatch(BaseModel):
    player_name: str
    variant: Optional[str] = None


def room_info(r: PokerRoom, open_only: bool = False) -> Optional[dict]:
    if open_only and (r.password or not r.open):
        return None
    waiting = len(r.players) == 1 and r.stage == "lobby"
    return {
        "id": r.id,
        "name": r.name,
        "variant": r.variant,
        "variant_name": VARIANTS[r.variant]["name"],
        "players": len(r.players),
        "max_players": 9,
        "stage": r.stage,
        "private": bool(r.password),
        "open": r.open and not r.password,
        "waiting": waiting,
        "quick_match": r.quick_match,
        "host_name": r.players[r.host_id].name if r.host_id and r.host_id in r.players else None,
    }


@app.get("/api/variants")
def get_variants():
    return [{"id": k, "name": v["name"]} for k, v in VARIANTS.items()]


@app.get("/api/rooms")
def list_rooms():
    return [info for r in rooms.values() if (info := room_info(r))]


@app.get("/api/rooms/open")
def list_open_rooms():
    result = [info for r in rooms.values() if (info := room_info(r, open_only=True)) and r.stage == "lobby"]
    result.sort(key=lambda x: (not x["waiting"], -x["players"]))
    return result


@app.post("/api/rooms")
def create_room(data: CreateRoom):
    if data.variant not in VARIANTS:
        return {"error": "Invalid variant"}
    rid = str(uuid.uuid4())[:8]
    rooms[rid] = PokerRoom(rid, data.name, data.variant, data.small_blind, data.buy_in, data.password)
    connections[rid] = {}
    return {"id": rid, "name": data.name, "variant": data.variant}


@app.post("/api/matchmaking/quick")
def quick_match(data: QuickMatch):
    variant = data.variant
    candidates = [
        r for r in rooms.values()
        if not r.password and r.stage == "lobby" and len(r.players) < 9
        and (variant is None or r.variant == variant)
    ]
    waiting = [r for r in candidates if r.quick_match and len(r.players) == 1]
    if waiting:
        room = random.choice(waiting)
        return room.request_join(data.player_name, auto=True)

    if candidates:
        room = random.choice(candidates)
        return room.request_join(data.player_name, auto=False)

    rid = str(uuid.uuid4())[:8]
    v = variant or "holdem"
    room = PokerRoom(rid, f"Quick #{rid}", v)
    room.quick_match = True
    rooms[rid] = room
    connections[rid] = {}
    return room.request_join(data.player_name, auto=False)


@app.post("/api/rooms/{room_id}/join")
def join_room(room_id: str, data: JoinRoom):
    room = rooms.get(room_id)
    if not room:
        return {"error": "Room not found"}
    return room.request_join(data.player_name, data.password, auto=False)


@app.get("/api/rooms/{room_id}/join-status/{request_id}")
def join_status(room_id: str, request_id: str):
    room = rooms.get(room_id)
    if not room:
        return {"status": "not_found"}
    return room.join_status(request_id)


async def broadcast(room_id: str):
    room = rooms.get(room_id)
    conns = connections.get(room_id, {})
    if not room:
        return
    for pid, ws in list(conns.items()):
        try:
            await ws.send_json({"type": "state", "data": room.state_for(pid)})
        except Exception:
            pass


@app.websocket("/ws/{room_id}/{player_id}")
async def ws_endpoint(ws: WebSocket, room_id: str, player_id: str):
    await ws.accept()
    room = rooms.get(room_id)
    if not room or player_id not in room.players:
        await ws.close()
        return
    connections.setdefault(room_id, {})[player_id] = ws
    room.players[player_id].connected = True
    await ws.send_json({"type": "state", "data": room.state_for(player_id)})

    try:
        while True:
            msg = await ws.receive_json()
            action = msg.get("action")

            if action == "start":
                err = room.start_game()
                if err:
                    await ws.send_json({"type": "error", "message": err})
                else:
                    for pid, cws in list(connections.get(room_id, {}).items()):
                        try:
                            await cws.send_json({"type": "game_started"})
                        except Exception:
                            pass
            elif action == "next_hand":
                err = room.next_hand()
                if err:
                    await ws.send_json({"type": "error", "message": err})
            elif action == "accept":
                err = room.accept_player(player_id, msg.get("request_id", ""))
                if err:
                    await ws.send_json({"type": "error", "message": err})
            elif action == "reject":
                err = room.reject_player(player_id, msg.get("request_id", ""))
                if err:
                    await ws.send_json({"type": "error", "message": err})
            elif action == "chat":
                chat_msg = room.add_chat(player_id, msg.get("text", ""))
                if chat_msg:
                    for pid, cws in list(connections.get(room_id, {}).items()):
                        try:
                            await cws.send_json({"type": "chat", "data": chat_msg})
                        except Exception:
                            pass
            elif action in ("fold", "check", "call", "raise", "all_in", "draw"):
                err = room.action(player_id, action, msg.get("amount", 0))
                if err:
                    await ws.send_json({"type": "error", "message": err})
            elif action == "leave":
                room.remove_player(player_id)
                break

            if action != "chat":
                await broadcast(room_id)
    except WebSocketDisconnect:
        room.remove_player(player_id)
        connections.get(room_id, {}).pop(player_id, None)
        await broadcast(room_id)


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
