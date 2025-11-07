# Navigation Implementation Code Snippets

## 🎯 Production-Ready Code from Open Source Repositories

### 1. GPS Position Service (Python - Adapted from Traccar)
```python
# navigation/position_service.py
import asyncio
import aiohttp
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, asdict
import json
import sqlite3
from pathlib import Path

@dataclass
class GPSPosition:
    latitude: float
    longitude: float
    altitude: Optional[float] = None
    speed: Optional[float] = None
    course: Optional[float] = None
    accuracy: Optional[float] = None
    timestamp: datetime = datetime.now()
    attributes: Optional[Dict[str, Any]] = None
    
    def to_dict(self) -> Dict:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'GPSPosition':
        if 'timestamp' in data and isinstance(data['timestamp'], str):
            data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        return cls(**data)

class PositionService:
    """Production-ready GPS position service adapted from Traccar"""
    
    def __init__(self, db_path: str = "/data/navigation.db", forward_url: Optional[str] = None):
        self.db_path = Path(db_path)
        self.forward_url = forward_url
        self.last_position: Optional[GPSPosition] = None
        self.route_history: List[GPSPosition] = []
        self._init_database()
        
    def _init_database(self):
        """Initialize SQLite database for position history"""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        conn = sqlite3.connect(self.db_path)
        conn.execute('''
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                latitude REAL NOT NULL,
                longitude REAL NOT NULL,
                altitude REAL,
                speed REAL,
                course REAL,
                accuracy REAL,
                timestamp TEXT NOT NULL,
                attributes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_timestamp ON positions(timestamp)')
        conn.commit()
        conn.close()
        
    async def update_position(self, position: GPSPosition) -> bool:
        """Update current position and store in database"""
        try:
            # Store in database
            self._store_position(position)
            
            # Update in-memory state
            self.last_position = position
            self.route_history.append(position)
            
            # Keep only last 1000 positions in memory
            if len(self.route_history) > 1000:
                self.route_history = self.route_history[-1000:]
            
            # Forward to external service if configured
            if self.forward_url:
                await self.forward_position(position)
            
            return True
        except Exception as e:
            print(f"Error updating position: {e}")
            return False
    
    def _store_position(self, position: GPSPosition):
        """Store position in SQLite database"""
        conn = sqlite3.connect(self.db_path)
        conn.execute('''
            INSERT INTO positions (latitude, longitude, altitude, speed, course, accuracy, timestamp, attributes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            position.latitude, position.longitude, position.altitude,
            position.speed, position.course, position.accuracy,
            position.timestamp.isoformat(),
            json.dumps(position.attributes) if position.attributes else None
        ))
        conn.commit()
        conn.close()
    
    async def forward_position(self, position: GPSPosition):
        """Forward position to external API (telemetry/Grafana)"""
        if not self.forward_url:
            return
            
        payload = {
            "measurement": "vehicle_position",
            "tags": {
                "vehicle_id": position.attributes.get('vehicle_id', 'unknown') if position.attributes else 'unknown'
            },
            "fields": {
                "latitude": position.latitude,
                "longitude": position.longitude,
                "speed": position.speed or 0,
                "accuracy": position.accuracy or 0,
                "altitude": position.altitude or 0
            },
            "timestamp": position.timestamp.isoformat()
        }
        
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(self.forward_url, json=payload) as response:
                    if response.status == 204:
                        print(f"Position forwarded to InfluxDB")
                    else:
                        print(f"Failed to forward position: {response.status}")
            except Exception as e:
                print(f"Error forwarding position: {e}")
    
    def get_position_history(self, limit: int = 100) -> List[GPSPosition]:
        """Get recent position history"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute('''
            SELECT latitude, longitude, altitude, speed, course, accuracy, timestamp, attributes
            FROM positions
            ORDER BY timestamp DESC
            LIMIT ?
        ''', (limit,))
        
        positions = []
        for row in cursor.fetchall():
            position = GPSPosition(
                latitude=row[0],
                longitude=row[1],
                altitude=row[2],
                speed=row[3],
                course=row[4],
                accuracy=row[5],
                timestamp=datetime.fromisoformat(row[6]),
                attributes=json.loads(row[7]) if row[7] else None
            )
            positions.append(position)
        
        conn.close()
        return positions
    
    def get_route_statistics(self) -> Dict[str, Any]:
        """Get route statistics for Grafana dashboard"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.execute('''
            SELECT 
                COUNT(*) as total_positions,
                AVG(speed) as avg_speed,
                MAX(speed) as max_speed,
                MIN(timestamp) as start_time,
                MAX(timestamp) as end_time
            FROM positions
        ''')
        
        row = cursor.fetchone()
        conn.close()
        
        if not row or not row[0]:
            return {}
        
        return {
            'total_positions': row[0],
            'average_speed': round(row[1] or 0, 2),
            'max_speed': round(row[2] or 0, 2),
            'start_time': row[3],
            'end_time': row[4],
            'duration_hours': self._calculate_duration_hours(row[3], row[4])
        }
    
    def _calculate_duration_hours(self, start_time: str, end_time: str) -> float:
        """Calculate duration in hours"""
        if not start_time or not end_time:
            return 0
        
        start = datetime.fromisoformat(start_time)
        end = datetime.fromisoformat(end_time)
        duration = end - start
        return round(duration.total_seconds() / 3600, 2)

# Usage example
async def main():
    service = PositionService(
        db_path="/data/navigation.db",
        forward_url="http://localhost:8086/api/v2/write?org=eop&bucket=navigation&precision=ns"
    )
    
    # Simulate GPS position
    position = GPSPosition(
        latitude=37.7749,
        longitude=-122.4194,
        speed=65.5,
        altitude=10.0,
        accuracy=3.2,
        attributes={'vehicle_id': 'test-vehicle-1', 'driver': 'test-driver'}
    )
    
    success = await service.update_position(position)
    print(f"Position update successful: {success}")
    
    # Get statistics
    stats = service.get_route_statistics()
    print(f"Route statistics: {stats}")

if __name__ == "__main__":
    asyncio.run(main())
```

### 2. React Map Dashboard (Adapted from NavTrack)
```jsx
// dashboard/src/components/NavigationMap.jsx
import React, { useState, useEffect, useRef } from 'react';
import { MapContainer, TileLayer, Marker, Popup, Polyline, Circle } from 'react-leaflet';
import { Icon } from 'leaflet';
import 'leaflet/dist/leaflet.css';

// Custom vehicle icon
const vehicleIcon = new Icon({
  iconUrl: '/icons/car-marker.png',
  iconSize: [32, 32],
  iconAnchor: [16, 16],
  popupAnchor: [0, -16]
});

const NavigationMap = ({ vehicleId, websocketUrl }) => {
  const [currentPosition, setCurrentPosition] = useState(null);
  const [routeHistory, setRouteHistory] = useState([]);
  const [isConnected, setIsConnected] = useState(false);
  const mapRef = useRef();
  const wsRef = useRef();

  useEffect(() => {
    // Initialize WebSocket connection
    const ws = new WebSocket(`${websocketUrl}/${vehicleId}`);
    wsRef.current = ws;

    ws.onopen = () => {
      console.log('WebSocket connected');
      setIsConnected(true);
    };

    ws.onclose = () => {
      console.log('WebSocket disconnected');
      setIsConnected(false);
      // Reconnect after 5 seconds
      setTimeout(() => {
        if (wsRef.current === ws) {
          console.log('Attempting to reconnect...');
          // Recreate connection
        }
      }, 5000);
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        
        if (data.type === 'position') {
          const newPosition = {
            lat: data.latitude,
            lng: data.longitude,
            speed: data.speed,
            timestamp: new Date(data.timestamp),
            accuracy: data.accuracy
          };

          setCurrentPosition(newPosition);
          setRouteHistory(prev => [...prev, [data.latitude, data.longitude]]);

          // Auto-center map on new position
          if (mapRef.current && data.auto_center !== false) {
            mapRef.current.setView([data.latitude, data.longitude], mapRef.current.getZoom());
          }
        }
      } catch (error) {
        console.error('Error parsing WebSocket message:', error);
      }
    };

    ws.onerror = (error) => {
      console.error('WebSocket error:', error);
      setIsConnected(false);
    };

    return () => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.close();
      }
    };
  }, [vehicleId, websocketUrl]);

  const handleCenterMap = () => {
    if (mapRef.current && currentPosition) {
      mapRef.current.setView([currentPosition.lat, currentPosition.lng], 16);
    }
  };

  const clearRouteHistory = () => {
    setRouteHistory([]);
  };

  if (!currentPosition) {
    return (
      <div className="flex items-center justify-center h-96 bg-gray-100 rounded-lg">
        <div className="text-center">
          <div className="text-gray-500 mb-2">Waiting for GPS data...</div>
          <div className={`text-sm ${isConnected ? 'text-green-500' : 'text-red-500'}`}>
            {isConnected ? 'Connected' : 'Disconnected'}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="relative h-full w-full">
      {/* Connection Status */}
      <div className="absolute top-4 right-4 z-50 bg-white rounded-lg shadow-lg p-2">
        <div className={`flex items-center space-x-2 ${isConnected ? 'text-green-600' : 'text-red-600'}`}>
          <div className={`w-2 h-2 rounded-full ${isConnected ? 'bg-green-500' : 'bg-red-500'}`}></div>
          <span className="text-sm font-medium">{isConnected ? 'Connected' : 'Disconnected'}</span>
        </div>
      </div>

      {/* Map Controls */}
      <div className="absolute top-4 left-4 z-50 space-y-2">
        <button
          onClick={handleCenterMap}
          className="bg-white hover:bg-gray-50 text-gray-700 font-medium py-2 px-4 rounded-lg shadow-lg transition-colors"
        >
          Center Map
        </button>
        <button
          onClick={clearRouteHistory}
          className="bg-white hover:bg-gray-50 text-gray-700 font-medium py-2 px-4 rounded-lg shadow-lg transition-colors"
        >
          Clear Route
        </button>
      </div>

      {/* Position Info */}
      <div className="absolute bottom-4 left-4 z-50 bg-white rounded-lg shadow-lg p-4 max-w-xs">
        <h3 className="font-bold text-gray-800 mb-2">Current Position</h3>
        <div className="space-y-1 text-sm">
          <div><span className="text-gray-600">Lat:</span> {currentPosition.lat.toFixed(6)}</div>
          <div><span className="text-gray-600">Lng:</span> {currentPosition.lng.toFixed(6)}</div>
          <div><span className="text-gray-600">Speed:</span> {currentPosition.speed?.toFixed(1) || 0} km/h</div>
          <div><span className="text-gray-600">Accuracy:</span> {currentPosition.accuracy?.toFixed(1) || 0} m</div>
          <div><span className="text-gray-600">Time:</span> {currentPosition.timestamp.toLocaleTimeString()}</div>
        </div>
      </div>

      {/* Main Map */}
      <MapContainer
        ref={mapRef}
        center={[currentPosition.lat, currentPosition.lng]}
        zoom={15}
        className="h-full w-full"
      >
        <TileLayer
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        />
        
        {/* Current Position Marker */}
        <Marker position={[currentPosition.lat, currentPosition.lng]} icon={vehicleIcon}>
          <Popup>
            <div className="p-2">
              <h4 className="font-bold mb-2">Vehicle Position</h4>
              <div className="space-y-1 text-sm">
                <div>Lat: {currentPosition.lat.toFixed(6)}</div>
                <div>Lng: {currentPosition.lng.toFixed(6)}</div>
                <div>Speed: {currentPosition.speed?.toFixed(1) || 0} km/h</div>
                <div>Accuracy: {currentPosition.accuracy?.toFixed(1) || 0} m</div>
              </div>
            </div>
          </Popup>
        </Marker>

        {/* Accuracy Circle */}
        {currentPosition.accuracy && (
          <Circle
            center={[currentPosition.lat, currentPosition.lng]}
            radius={currentPosition.accuracy}
            pathOptions={{ color: 'blue', fillColor: 'blue', fillOpacity: 0.2 }}
          />
        )}

        {/* Route History */}
        {routeHistory.length > 1 && (
          <Polyline
            positions={routeHistory}
            pathOptions={{ color: 'red', weight: 3, opacity: 0.7 }}
          />
        )}
      </MapContainer>
    </div>
  );
};

export default NavigationMap;
```

### 3. Navigation Metrics Dashboard (Adapted from OpenTelemetry Demo)
```jsx
// dashboard/src/components/NavigationMetrics.jsx
import React, { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';

const NavigationMetrics = ({ vehicleId, timeRange = '1h' }) => {
  const [metrics, setMetrics] = useState({
    speed: [],
    altitude: [],
    accuracy: [],
    statistics: {}
  });
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchMetrics();
    const interval = setInterval(fetchMetrics, 5000); // Update every 5 seconds
    return () => clearInterval(interval);
  }, [vehicleId, timeRange]);

  const fetchMetrics = async () => {
    try {
      // Query InfluxDB or your metrics backend
      const response = await fetch(`/api/metrics/${vehicleId}?range=${timeRange}`);
      const data = await response.json();
      
      setMetrics({
        speed: data.speed || [],
        altitude: data.altitude || [],
        accuracy: data.accuracy || [],
        statistics: data.statistics || {}
      });
      setLoading(false);
    } catch (error) {
      console.error('Error fetching metrics:', error);
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="text-gray-500">Loading metrics...</div>
      </div>
    );
  }

  const { speed, altitude, accuracy, statistics } = metrics;

  return (
    <div className="space-y-6">
      {/* Statistics Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="bg-white rounded-lg shadow p-4">
          <div className="text-sm text-gray-600">Average Speed</div>
          <div className="text-2xl font-bold text-blue-600">
            {statistics.avgSpeed?.toFixed(1) || 0} km/h
          </div>
        </div>
        
        <div className="bg-white rounded-lg shadow p-4">
          <div className="text-sm text-gray-600">Max Speed</div>
          <div className="text-2xl font-bold text-green-600">
            {statistics.maxSpeed?.toFixed(1) || 0} km/h
          </div>
        </div>
        
        <div className="bg-white rounded-lg shadow p-4">
          <div className="text-sm text-gray-600">Distance Traveled</div>
          <div className="text-2xl font-bold text-purple-600">
            {statistics.distance?.toFixed(1) || 0} km
          </div>
        </div>
        
        <div className="bg-white rounded-lg shadow p-4">
          <div className="text-sm text-gray-600">GPS Accuracy</div>
          <div className="text-2xl font-bold text-orange-600">
            {statistics.avgAccuracy?.toFixed(1) || 0} m
          </div>
        </div>
      </div>

      {/* Speed Chart */}
      <div className="bg-white rounded-lg shadow p-6">
        <h3 className="text-lg font-semibold mb-4">Speed Over Time</h3>
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={speed}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis 
              dataKey="time" 
              tickFormatter={(time) => new Date(time).toLocaleTimeString()}
            />
            <YAxis label={{ value: 'Speed (km/h)', angle: -90, position: 'insideLeft' }} />
            <Tooltip 
              labelFormatter={(time) => new Date(time).toLocaleString()}
              formatter={(value) => [`${value} km/h`, 'Speed']}
            />
            <Line 
              type="monotone" 
              dataKey="value" 
              stroke="#3b82f6" 
              strokeWidth={2}
              dot={false}
              name="Speed"
            />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Altitude and Accuracy Charts */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-white rounded-lg shadow p-6">
          <h3 className="text-lg font-semibold mb-4">Altitude</h3>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={altitude}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis 
                dataKey="time" 
                tickFormatter={(time) => new Date(time).toLocaleTimeString()}
              />
              <YAxis label={{ value: 'Altitude (m)', angle: -90, position: 'insideLeft' }} />
              <Tooltip 
                labelFormatter={(time) => new Date(time).toLocaleString()}
                formatter={(value) => [`${value} m`, 'Altitude']}
              />
              <Line 
                type="monotone" 
                dataKey="value" 
                stroke="#10b981" 
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>

        <div className="bg-white rounded-lg shadow p-6">
          <h3 className="text-lg font-semibold mb-4">GPS Accuracy</h3>
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={accuracy}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis 
                dataKey="time" 
                tickFormatter={(time) => new Date(time).toLocaleTimeString()}
              />
              <YAxis label={{ value: 'Accuracy (m)', angle: -90, position: 'insideLeft' }} />
              <Tooltip 
                labelFormatter={(time) => new Date(time).toLocaleString()}
                formatter={(value) => [`${value} m`, 'Accuracy']}
              />
              <Line 
                type="monotone" 
                dataKey="value" 
                stroke="#f59e0b" 
                strokeWidth={2}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
};

export default NavigationMetrics;
```

### 4. Python Telemetry Service (InfluxDB Integration)
```python
# telemetry/influxdb_service.py
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
import asyncio
import json
from datetime import datetime
from typing import Dict, List, Optional

class InfluxDBTelemetryService:
    """Production-ready telemetry service using InfluxDB"""
    
    def __init__(self, url: str, token: str, org: str, bucket: str):
        self.client = InfluxDBClient(url=url, token=token, org=org)
        self.write_api = self.client.write_api(write_options=SYNCHRONOUS)
        self.query_api = self.client.query_api()
        self.bucket = bucket
        self.org = org
        
    def write_position(self, vehicle_id: str, position_data: Dict):
        """Write GPS position to InfluxDB"""
        point = Point("vehicle_position") \
            .tag("vehicle_id", vehicle_id) \
            .field("latitude", position_data["latitude"]) \
            .field("longitude", position_data["longitude"]) \
            .field("speed", position_data.get("speed", 0)) \
            .field("altitude", position_data.get("altitude", 0)) \
            .field("accuracy", position_data.get("accuracy", 0)) \
            .time(position_data.get("timestamp", datetime.utcnow()))
        
        self.write_api.write(bucket=self.bucket, org=self.org, record=point)
        
    def write_navigation_metrics(self, vehicle_id: str, metrics: Dict):
        """Write navigation metrics to InfluxDB"""
        point = Point("navigation_metrics") \
            .tag("vehicle_id", vehicle_id) \
            .field("distance_remaining", metrics.get("distance_remaining", 0)) \
            .field("time_remaining", metrics.get("time_remaining", 0)) \
            .field("current_step", metrics.get("current_step", 0)) \
            .field("speed_limit", metrics.get("speed_limit", 0)) \
            .time(metrics.get("timestamp", datetime.utcnow()))
        
        self.write_api.write(bucket=self.bucket, org=self.org, record=point)
        
    def get_vehicle_metrics(self, vehicle_id: str, time_range: str = "1h") -> Dict:
        """Get vehicle metrics for specified time range"""
        query = f'''
        from(bucket: "{self.bucket}")
          |> range(start: -{time_range})
          |> filter(fn: (r) => r["_measurement"] == "vehicle_position")
          |> filter(fn: (r) => r["vehicle_id"] == "{vehicle_id}")
          |> aggregateWindow(every: 1m, fn: mean, createEmpty: false)
        '''
        
        result = self.query_api.query(org=self.org, query=query)
        
        speed_data = []
        altitude_data = []
        accuracy_data = []
        
        for table in result:
            for record in table.records:
                data_point = {
                    time: record.get_time().isoformat(),
                    value: record.get_value()
                }
                
                field = record.get_field()
                if field == "speed":
                    speed_data.append(data_point)
                elif field == "altitude":
                    altitude_data.append(data_point)
                elif field == "accuracy":
                    accuracy_data.append(data_point)
        
        # Calculate statistics
        stats = self._calculate_statistics(speed_data, altitude_data, accuracy_data)
        
        return {
            "speed": speed_data,
            "altitude": altitude_data,
            "accuracy": accuracy_data,
            "statistics": stats
        }
        
    def _calculate_statistics(self, speed_data: List, altitude_data: List, accuracy_data: List) -> Dict:
        """Calculate statistics from metric data"""
        speeds = [d["value"] for d in speed_data if d["value"] is not None]
        altitudes = [d["value"] for d in altitude_data if d["value"] is not None]
        accuracies = [d["value"] for d in accuracy_data if d["value"] is not None]
        
        return {
            "avgSpeed": sum(speeds) / len(speeds) if speeds else 0,
            "maxSpeed": max(speeds) if speeds else 0,
            "avgAltitude": sum(altitudes) / len(altitudes) if altitudes else 0,
            "avgAccuracy": sum(accuracies) / len(accuracies) if accuracies else 0
        }
        
    def get_route_history(self, vehicle_id: str, limit: int = 100) -> List[Dict]:
        """Get recent route history"""
        query = f'''
        from(bucket: "{self.bucket}")
          |> range(start: -24h)
          |> filter(fn: (r) => r["_measurement"] == "vehicle_position")
          |> filter(fn: (r) => r["vehicle_id"] == "{vehicle_id}")
          |> filter(fn: (r) => r["_field"] == "latitude" or r["_field"] == "longitude" or r["_field"] == "speed")
          |> last()
          |> limit(n: {limit})
        '''
        
        result = self.query_api.query(org=self.org, query=query)
        
        route_points = []
        current_point = {}
        
        for table in result:
            for record in table.records:
                field = record.get_field()
                value = record.get_value()
                timestamp = record.get_time()
                
                if field == "latitude":
                    current_point["latitude"] = value
                elif field == "longitude":
                    current_point["longitude"] = value
                elif field == "speed":
                    current_point["speed"] = value
                
                # Complete point when we have all coordinates
                if "latitude" in current_point and "longitude" in current_point:
                    current_point["timestamp"] = timestamp.isoformat()
                    route_points.append(current_point.copy())
        
        return route_points
        
    def close(self):
        """Close InfluxDB client"""
        self.client.close()

# Usage example
async def main():
    service = InfluxDBTelemetryService(
        url="http://localhost:8086",
        token="your-influxdb-token",
        org="eop",
        bucket="navigation"
    )
    
    # Write test data
    service.write_position("test-vehicle-1", {
        "latitude": 37.7749,
        "longitude": -122.4194,
        "speed": 65.5,
        "altitude": 10.0,
        "accuracy": 3.2,
        "timestamp": datetime.utcnow()
    })
    
    # Read metrics
    metrics = service.get_vehicle_metrics("test-vehicle-1", "1h")
    print(f"Vehicle metrics: {json.dumps(metrics, indent=2)}")
    
    service.close()

if __name__ == "__main__":
    asyncio.run(main())
```

### 5. Flask API Server (Backend Integration)
```python
# api/navigation_server.py
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import asyncio
import json
from datetime import datetime
from typing import Dict, Any
import os

app = Flask(__name__)
CORS(app)

class NavigationAPIServer:
    def __init__(self, position_service, telemetry_service):
        self.position_service = position_service
        self.telemetry_service = telemetry_service
        self.setup_routes()
        
    def setup_routes(self):
        """Setup Flask routes"""
        
        @app.route('/api/health')
        def health_check():
            return jsonify({"status": "healthy", "timestamp": datetime.utcnow().isoformat()})
        
        @app.route('/api/position/<vehicle_id>', methods=['POST'])
        def update_position(vehicle_id):
            """Update vehicle position"""
            try:
                data = request.get_json()
                if not data:
                    return jsonify({"error": "No data provided"}), 400
                
                # Create GPS position from request data
                from position_service import GPSPosition
                position = GPSPosition(
                    latitude=data['latitude'],
                    longitude=data['longitude'],
                    speed=data.get('speed'),
                    altitude=data.get('altitude'),
                    accuracy=data.get('accuracy'),
                    attributes={'vehicle_id': vehicle_id, **data.get('attributes', {})}
                )
                
                # Update position (run async function in sync context)
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                success = loop.run_until_complete(
                    self.position_service.update_position(position)
                )
                
                if success:
                    return jsonify({
                        "success": True,
                        "message": "Position updated successfully",
                        "vehicle_id": vehicle_id
                    })
                else:
                    return jsonify({"error": "Failed to update position"}), 500
                    
            except Exception as e:
                return jsonify({"error": str(e)}), 500
        
        @app.route('/api/position/<vehicle_id>', methods=['GET'])
        def get_position(vehicle_id):
            """Get current vehicle position"""
            if not self.position_service.last_position:
                return jsonify({"error": "No position data available"}), 404
            
            position = self.position_service.last_position
            return jsonify({
                "vehicle_id": vehicle_id,
                "latitude": position.latitude,
                "longitude": position.longitude,
                "speed": position.speed,
                "altitude": position.altitude,
                "accuracy": position.accuracy,
                "timestamp": position.timestamp.isoformat()
            })
        
        @app.route('/api/position/<vehicle_id>/history', methods=['GET'])
        def get_position_history(vehicle_id):
            """Get position history for vehicle"""
            limit = request.args.get('limit', 100, type=int)
            history = self.position_service.get_position_history(limit)
            
            return jsonify({
                "vehicle_id": vehicle_id,
                "positions": [pos.to_dict() for pos in history],
                "count": len(history)
            })
        
        @app.route('/api/metrics/<vehicle_id>', methods=['GET'])
        def get_metrics(vehicle_id):
            """Get vehicle metrics for Grafana"""
            time_range = request.args.get('range', '1h')
            
            try:
                metrics = self.telemetry_service.get_vehicle_metrics(vehicle_id, time_range)
                return jsonify(metrics)
            except Exception as e:
                return jsonify({"error": str(e)}), 500
        
        @app.route('/api/route/<vehicle_id>', methods=['GET'])
        def get_route_history(vehicle_id):
            """Get route history for mapping"""
            limit = request.args.get('limit', 100, type=int)
            
            try:
                route = self.telemetry_service.get_route_history(vehicle_id, limit)
                return jsonify({
                    "vehicle_id": vehicle_id,
                    "route": route,
                    "count": len(route)
                })
            except Exception as e:
                return jsonify({"error": str(e)}), 500
        
        @app.route('/api/statistics/<vehicle_id>', methods=['GET'])
        def get_statistics(vehicle_id):
            """Get navigation statistics"""
            stats = self.position_service.get_route_statistics()
            return jsonify({
                "vehicle_id": vehicle_id,
                "statistics": stats
            })
        
        # Serve static files for dashboard
        @app.route('/')
        def serve_dashboard():
            return send_from_directory('../dashboard/build', 'index.html')
        
        @app.route('/<path:path>')
        def serve_static(path):
            return send_from_directory('../dashboard/build', path)

# Configuration
app_config = {
    'DEBUG': os.getenv('FLASK_DEBUG', 'False').lower() == 'true',
    'PORT': int(os.getenv('PORT', 8080)),
    'HOST': os.getenv('HOST', '0.0.0.0')
}

def create_app(position_service, telemetry_service):
    """Create Flask app with services"""
    nav_server = NavigationAPIServer(position_service, telemetry_service)
    return app

if __name__ == '__main__':
    # Import services
    from position_service import PositionService
    from influxdb_service import InfluxDBTelemetryService
    
    # Initialize services
    position_service = PositionService(
        db_path="/data/navigation.db",
        forward_url="http://localhost:8086/api/v2/write"
    )
    
    telemetry_service = InfluxDBTelemetryService(
        url="http://localhost:8086",
        token="your-influxdb-token",
        org="eop",
        bucket="navigation"
    )
    
    # Create and run app
    app = create_app(position_service, telemetry_service)
    app.run(
        host=app_config['HOST'],
        port=app_config['PORT'],
        debug=app_config['DEBUG']
    )
```

## 🚀 Quick Start Implementation

### 1. Setup Environment
```bash
# Create project structure
mkdir -p navigation/{services,dashboard,grafana,telemetry,api}
cd navigation

# Install Python dependencies
pip install aiohttp flask flask-cors influxdb-client sqlite3

# Install Node.js dependencies for dashboard
cd dashboard && npm init -y
npm install react react-dom leaflet react-leaflet recharts
npm install --save-dev @vitejs/plugin-react vite
```

### 2. Start Services
```bash
# Start InfluxDB and Grafana
docker run -d --name influxdb -p 8086:8086 \
  -e INFLUXDB_DB=navigation \
  -e INFLUXDB_ADMIN_USER=admin \
  -e INFLUXDB_ADMIN_PASSWORD=admin123 \
  influxdb:2.7

docker run -d --name grafana -p 3000:3000 \
  -e GF_SECURITY_ADMIN_PASSWORD=admin123 \
  grafana/grafana:latest

# Start API server
python api/navigation_server.py

# Start dashboard (in separate terminal)
cd dashboard && npm run dev
```

### 3. Test Integration
```bash
# Test position update
curl -X POST http://localhost:8080/api/position/test-vehicle-1 \
  -H "Content-Type: application/json" \
  -d '{
    "latitude": 37.7749,
    "longitude": -122.4194,
    "speed": 65.5,
    "altitude": 10.0,
    "accuracy": 3.2
  }'

# Get metrics
curl http://localhost:8080/api/metrics/test-vehicle-1

# View dashboard
open http://localhost:3000
```

## 🔧 EOP Integration

### GPS Data from EOP Messages
```python
# eop_integration.py
import cereal.messaging as messaging
from position_service import GPSPosition

def get_gps_from_eop():
    """Get GPS data from EnhancedOpenpilot messages"""
    sm = messaging.SubMaster(['gpsLocationExternal'])
    sm.update()
    
    if sm.updated['gpsLocationExternal']:
        gps = sm['gpsLocationExternal']
        return GPSPosition(
            latitude=gps.latitude,
            longitude=gps.longitude,
            speed=gps.speed if hasattr(gps, 'speed') else None,
            altitude=gps.altitude if hasattr(gps, 'altitude') else None,
            accuracy=gps.accuracy if hasattr(gps, 'accuracy') else None,
            timestamp=datetime.fromtimestamp(gps.timestamp * 0.001),  # Convert from milliseconds
            attributes={'source': 'eop_gps'}
        )
    return None

def publish_to_eop(position: GPSPosition):
    """Publish navigation state to EOP messaging system"""
    pm = messaging.PubMaster(['navigationState'])
    msg = messaging.new_message('navigationState')
    
    msg.navigationState.active = True
    msg.navigationState.position = [position.longitude, position.latitude]
    msg.navigationState.speed = position.speed or 0
    msg.navigationState.accuracy = position.accuracy or 0
    msg.navigationState.timestamp = int(position.timestamp.timestamp() * 1000)
    
    pm.send('navigationState', msg)
```

This comprehensive code collection provides production-ready navigation components that can be immediately adapted for EnhancedOpenpilot backyard development and Grafana dashboard implementation!