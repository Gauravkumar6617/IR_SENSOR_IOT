from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
import json

from database import SessionLocal, Detection, engine

app = FastAPI(title="IoT Detection System")

# CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# WebSocket connections
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []
    
    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
    
    def disconnect(self, websocket: WebSocket):
        self.active_connections.remove(websocket)
    
    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except:
                pass

manager = ConnectionManager()

# Database dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Models
class DetectionInput(BaseModel):
    device_id: str
    sensor_value: int
    distance: Optional[float] = None
    timestamp: Optional[float] = None

# Endpoints
@app.get("/")
def home():
    return {
        "system": "IoT Object Detection",
        "status": "online",
        "version": "2.0"
    }

@app.post("/detection")
async def create_detection(data: DetectionInput, db: Session = Depends(get_db)):
    """Receive detection from ESP32"""
    
    detection = Detection(
        device_id=data.device_id,
        sensor_value=data.sensor_value,
        distance=data.distance,
        timestamp=datetime.utcnow()
    )
    
    db.add(detection)
    db.commit()
    db.refresh(detection)
    
    # Broadcast to all connected WebSocket clients
    await manager.broadcast({
        "type": "new_detection",
        "data": detection.to_dict()
    })
    
    return {"status": "success", "id": detection.id}

@app.get("/stats")
def get_stats(db: Session = Depends(get_db)):
    """Get system statistics"""
    
    total = db.query(Detection).count()
    today = db.query(Detection).filter(
        Detection.timestamp >= datetime.utcnow().date()
    ).count()
    
    last_24h = db.query(Detection).filter(
        Detection.timestamp >= datetime.utcnow() - timedelta(hours=24)
    ).count()
    
    return {
        "total_detections": total,
        "today": today,
        "last_24h": last_24h
    }

@app.get("/detections")
def get_detections(
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db)
):
    """Get recent detections"""
    
    detections = db.query(Detection)\
        .order_by(Detection.timestamp.desc())\
        .offset(offset)\
        .limit(limit)\
        .all()
    
    return [d.to_dict() for d in detections]

@app.get("/analytics/hourly")
def get_hourly_analytics(hours: int = 24, db: Session = Depends(get_db)):
    """Get detections grouped by hour"""
    
    time_threshold = datetime.utcnow() - timedelta(hours=hours)
    
    detections = db.query(Detection).filter(
        Detection.timestamp >= time_threshold
    ).all()
    
    # Group by hour
    hourly_data = {}
    for detection in detections:
        hour_key = detection.timestamp.strftime("%Y-%m-%d %H:00")
        hourly_data[hour_key] = hourly_data.get(hour_key, 0) + 1
    
    return {
        "labels": list(hourly_data.keys()),
        "data": list(hourly_data.values())
    }

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket for real-time updates"""
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            # Echo back if needed
    except WebSocketDisconnect:
        manager.disconnect(websocket)
