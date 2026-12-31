from collections import defaultdict
import logging
from fastapi import WebSocket
from fastapi.encoders import jsonable_encoder

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self.rooms: dict[str, set[str]] = defaultdict(set)
        self.sockets: dict[str, WebSocket] = {}
        self.users: dict[str, str] = {}

    async def connect(self, conversation_id: str, socket_id: str, user_id: str, websocket: WebSocket):
        await websocket.accept()
        self.rooms[conversation_id].add(socket_id)
        self.sockets[socket_id] = websocket
        self.users[socket_id] = user_id

    def disconnect(self, conversation_id: str, socket_id: str):
        self.rooms[conversation_id].discard(socket_id)
        self.sockets.pop(socket_id, None)
        self.users.pop(socket_id, None)
        if not self.rooms[conversation_id]:
            self.rooms.pop(conversation_id, None)

    def connected_users(self, conversation_id: str) -> set[str]:
        return {
            self.users[socket_id]
            for socket_id in self.rooms.get(conversation_id, set())
            if socket_id in self.users
        }

    def is_user_connected(self, user_id: str) -> bool:
        return user_id in self.users.values()

    async def broadcast(self, conversation_id: str, event: dict, skip_user_id: str = None):
        dead = []
        for socket_id in list(self.rooms.get(conversation_id, set())):
            if skip_user_id and self.users.get(socket_id) == skip_user_id:
                continue
            websocket = self.sockets.get(socket_id)
            if websocket:
                try:
                    await websocket.send_json(jsonable_encoder(event))
                except (OSError, RuntimeError):
                    logger.warning("Removing disconnected websocket from conversation %s", conversation_id)
                    dead.append(socket_id)
        for socket_id in dead:
            self.disconnect(conversation_id, socket_id)

    async def send_to_user(self, conversation_id: str, user_id: str, event: dict):
        dead = []
        for socket_id in list(self.rooms.get(conversation_id, set())):
            if self.users.get(socket_id) != user_id:
                continue
            websocket = self.sockets.get(socket_id)
            if websocket:
                try:
                    await websocket.send_json(jsonable_encoder(event))
                except (OSError, RuntimeError):
                    logger.warning("Removing disconnected websocket for user %s", user_id)
                    dead.append(socket_id)
        for socket_id in dead:
            self.disconnect(conversation_id, socket_id)

    async def send_to_user_global(self, user_id: str, event: dict) -> int:
        """Send an event to every active WebSocket connection belonging to user_id across all rooms."""
        dead = []
        sent = 0
        payload = jsonable_encoder(event)
        for socket_id, uid in list(self.users.items()):
            if uid != user_id:
                continue
            websocket = self.sockets.get(socket_id)
            if websocket:
                try:
                    await websocket.send_json(payload)
                    sent += 1
                except (OSError, RuntimeError):
                    logger.warning("Removing disconnected websocket for user %s", user_id)
                    dead.append(socket_id)
        for socket_id in dead:
            conversation_id = next(
                (room_id for room_id, members in self.rooms.items() if socket_id in members),
                None,
            )
            if conversation_id:
                self.disconnect(conversation_id, socket_id)
        return sent

    async def broadcast_all(self, event: dict):
        dead = []
        for socket_id, websocket in list(self.sockets.items()):
            try:
                await websocket.send_json(jsonable_encoder(event))
            except (OSError, RuntimeError):
                logger.warning("Removing disconnected websocket during global broadcast")
                dead.append(socket_id)
        for socket_id in dead:
            conversation_id = next(
                (room_id for room_id, members in self.rooms.items() if socket_id in members),
                None,
            )
            if conversation_id:
                self.disconnect(conversation_id, socket_id)


manager = ConnectionManager()
