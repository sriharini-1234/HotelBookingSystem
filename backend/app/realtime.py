from fastapi import WebSocket, WebSocketDisconnect

from .auth import user_for_token


class ConnectionManager:
    def __init__(self):
        self.connections = set()

    async def connect(self, websocket: WebSocket) -> bool:
        token = websocket.cookies.get("hotel_session")
        if not token or user_for_token(token) is None:
            await websocket.close(code=4401)
            return False
        await websocket.accept()
        self.connections.add(websocket)
        return True

    def disconnect(self, websocket: WebSocket):
        self.connections.discard(websocket)

    async def broadcast(self, event: dict):
        disconnected = []
        for connection in tuple(self.connections):
            try:
                await connection.send_json(event)
            except (WebSocketDisconnect, OSError, RuntimeError):
                disconnected.append(connection)
        for connection in disconnected:
            self.disconnect(connection)


manager = ConnectionManager()
