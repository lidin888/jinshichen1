# EnhancedOpenpilot Navigation Implementation Plan

## Quick Start Guide

This document provides a practical implementation roadmap for adding navigation capabilities to EnhancedOpenpilot, focusing on backyard development that can scale to AWS integration with mobile app support and Grafana dashboards.

## Phase 1: Backyard Development (Weeks 1-4)

### Week 1: Basic Navigation Setup

#### 1.1 Mapbox Integration
```bash
# Install required packages
pip install mapbox-sdk-python requests aiohttp

# Create basic navigation service
mkdir -p /home/vcar/EnhancedOpenpilot/selfdrive/navigation
cd /home/vcar/EnhancedOpenpilot/selfdrive/navigation
```

Create `mapbox_service.py`:
```python
import os
import aiohttp
import json
from typing import Optional, Dict, List

class MapboxService:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.mapbox.com"
        
    async def geocode_address(self, address: str) -> Optional[Dict]:
        """Convert address to coordinates"""
        url = f"{self.base_url}/geocoding/v5/mapbox.places/{address}.json"
        params = {
            "access_token": self.api_key,
            "limit": 1,
            "types": "address,poi"
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status == 200:
                    data = await response.json()
                    if data["features"]:
                        feature = data["features"][0]
                        return {
                            "address": feature["place_name"],
                            "coordinates": feature["geometry"]["coordinates"],
                            "bbox": feature.get("bbox", None)
                        }
        return None
    
    async def calculate_route(self, start: List[float], end: List[float]) -> Optional[Dict]:
        """Calculate route between two points"""
        coordinates = f"{start[0]},{start[1]};{end[0]},{end[1]}"
        url = f"{self.base_url}/directions/v5/mapbox/driving/{coordinates}"
        params = {
            "access_token": self.api_key,
            "geometries": "geojson",
            "overview": "full",
            "annotations": "duration,distance,speed"
        }
        
        async with aiohttp.ClientSession() as session:
            async with session.get(url, params=params) as response:
                if response.status == 200:
                    return await response.json()
        return None
```

#### 1.2 Basic Navigation Manager
Create `navigation_manager.py`:
```python
import json
import asyncio
from typing import Optional, Dict, List
from mapbox_service import MapboxService

class NavigationManager:
    def __init__(self, mapbox_key: str):
        self.mapbox = MapboxService(mapbox_key)
        self.current_route = None
        self.current_position = None
        self.destination = None
        
    async def set_destination(self, destination_input: str) -> bool:
        """Set navigation destination from address or POI"""
        # Try to geocode the input
        location = await self.mapbox.geocode_address(destination_input)
        if location:
            self.destination = location
            await self.calculate_route()
            return True
        return False
    
    async def calculate_route(self) -> bool:
        """Calculate route from current position to destination"""
        if not self.destination or not self.current_position:
            return False
            
        route_data = await self.mapbox.calculate_route(
            self.current_position,
            self.destination["coordinates"]
        )
        
        if route_data and route_data["routes"]:
            self.current_route = route_data["routes"][0]
            return True
        return False
    
    def update_position(self, gps_coords: List[float]):
        """Update current GPS position"""
        self.current_position = gps_coords
        
    def get_next_instruction(self) -> Optional[Dict]:
        """Get next navigation instruction"""
        if not self.current_route:
            return None
            
        # Basic implementation - would need more sophisticated logic
        legs = self.current_route.get("legs", [])
        if legs and "steps" in legs[0]:
            next_step = legs[0]["steps"][0]
            return {
                "instruction": next_step.get("maneuver", {}).get("instruction", ""),
                "distance": next_step.get("distance", 0),
                "duration": next_step.get("duration", 0)
            }
        return None
```

### Week 2: Integration with EOP

#### 2.1 Cap'n Proto Message Definitions
Create `navigation.capnp` in `/home/vcar/EnhancedOpenpilot/cereal/`:
```capnp
@0xc8f5b3c2b3d4a8f5;

struct NavigationDestination {
  address @0 :Text;
  coordinate @1 :List(Float32);
  bbox @2 :List(Float32);
}

struct NavigationRoute {
  geometry @0 :Text;  # GeoJSON string
  distance @1 :Float32;
  duration @2 :Float32;
  legs @3 :List(NavigationLeg);
}

struct NavigationLeg {
  distance @0 :Float32;
  duration @1 :Float32;
  steps @2 :List(NavigationStep);
}

struct NavigationStep {
  instruction @0 :Text;
  distance @1 :Float32;
  duration @2 :Float32;
  maneuver @3 :Text;
  coordinates @4 :List(Float32);
}

struct NavigationStatus {
  active @0 :Bool;
  destination @1 :NavigationDestination;
  currentStep @2 :Int32;
  distanceRemaining @3 :Float32;
  timeRemaining @4 :Float32;
}
```

#### 2.2 Navigation Process Integration
Create `navigationd.py` in `/home/vcar/EnhancedOpenpilot/selfdrive/navigation/`:
```python
#!/usr/bin/env python3
import os
import asyncio
import json
from typing import Optional

from common.params import Params
from common.realtime import Ratekeeper
from selfdrive.navigation.navigation_manager import NavigationManager
import cereal.messaging as messaging

class NavigationDaemon:
    def __init__(self):
        self.params = Params()
        self.pm = messaging.PubMaster(['navigationState'])
        self.sm = messaging.SubMaster(['gpsLocationExternal', 'deviceState'])
        
        # Get Mapbox API key from params or environment
        mapbox_key = self.params.get("MapboxApiKey", encoding="utf-8") or os.getenv("MAPBOX_API_KEY")
        if not mapbox_key:
            raise ValueError("Mapbox API key not found")
            
        self.navigation_manager = NavigationManager(mapbox_key)
        self.rk = Ratekeeper(1.0, print_delay_threshold=10.0)
        
    async def update_navigation_state(self):
        """Update navigation state and publish to messaging system"""
        msg = messaging.new_message('navigationState')
        
        if self.navigation_manager.current_route:
            route_data = self.navigation_manager.current_route
            msg.navigationState.active = True
            msg.navigationState.distanceRemaining = route_data.get("distance", 0)
            msg.navigationState.timeRemaining = route_data.get("duration", 0)
            
            # Get current step info
            next_instruction = self.navigation_manager.get_next_instruction()
            if next_instruction:
                msg.navigationState.currentInstruction = next_instruction["instruction"]
                msg.navigationState.nextDistance = next_instruction["distance"]
        else:
            msg.navigationState.active = False
            
        self.pm.send('navigationState', msg)
        
    async def handle_destination_request(self, destination: str) -> bool:
        """Handle destination setting request"""
        success = await self.navigation_manager.set_destination(destination)
        if success:
            # Save to params for persistence
            self.params.put("NavDestination", destination)
        return success
        
    async def run(self):
        """Main navigation daemon loop"""
        print("Starting navigation daemon...")
        
        while True:
            self.sm.update()
            
            # Update GPS position
            if self.sm.updated["gpsLocationExternal"]:
                gps_msg = self.sm["gpsLocationExternal"]
                coords = [gps_msg.longitude, gps_msg.latitude]
                self.navigation_manager.update_position(coords)
            
            # Update navigation state
            await self.update_navigation_state()
            
            # Check for destination requests (would need proper messaging)
            # This is a simplified implementation
            
            self.rk.keep_time()

if __name__ == "__main__":
    daemon = NavigationDaemon()
    asyncio.run(daemon.run())
```

### Week 3: Simple Web Interface

#### 3.1 Flask Web Server
Create `web_server.py` in `/home/vcar/EnhancedOpenpilot/selfdrive/navigation/`:
```python
from flask import Flask, request, jsonify, render_template_string
import asyncio
import json
from navigation_manager import NavigationManager

app = Flask(__name__)

# Simple HTML interface
HTML_TEMPLATE = '''
<!DOCTYPE html>
<html>
<head>
    <title>EOP Navigation</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { font-family: Arial; margin: 20px; }
        .container { max-width: 400px; margin: 0 auto; }
        input, button { width: 100%; padding: 10px; margin: 10px 0; }
        button { background: #4CAF50; color: white; border: none; cursor: pointer; }
        button:hover { background: #45a049; }
        .status { padding: 10px; margin: 10px 0; border-radius: 5px; }
        .success { background: #d4edda; color: #155724; }
        .error { background: #f8d7da; color: #721c24; }
    </style>
</head>
<body>
    <div class="container">
        <h1>EOP Navigation</h1>
        
        <form id="navForm">
            <input type="text" id="destination" placeholder="Enter destination address" required>
            <button type="submit">Navigate</button>
        </form>
        
        <div id="status"></div>
        
        <div id="routeInfo" style="display:none;">
            <h3>Route Information</h3>
            <p>Distance: <span id="distance"></span></p>
            <p>Duration: <span id="duration"></span></p>
        </div>
    </div>
    
    <script>
        document.getElementById('navForm').onsubmit = async function(e) {
            e.preventDefault();
            const destination = document.getElementById('destination').value;
            const statusDiv = document.getElementById('status');
            
            statusDiv.innerHTML = '<div class="status">Setting destination...</div>';
            
            try {
                const response = await fetch('/navigate', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({destination: destination})
                });
                
                const data = await response.json();
                
                if (data.success) {
                    statusDiv.innerHTML = '<div class="status success">Navigation started!</div>';
                    document.getElementById('routeInfo').style.display = 'block';
                    document.getElementById('distance').textContent = data.distance + ' km';
                    document.getElementById('duration').textContent = data.duration + ' min';
                } else {
                    statusDiv.innerHTML = '<div class="status error">Failed: ' + data.error + '</div>';
                }
            } catch (error) {
                statusDiv.innerHTML = '<div class="status error">Network error</div>';
            }
        }
    </script>
</body>
</html>
'''

# Global navigation manager (simplified)
nav_manager = None

def init_navigation_manager(mapbox_key):
    global nav_manager
    nav_manager = NavigationManager(mapbox_key)

@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)

@app.route('/navigate', methods=['POST'])
def navigate():
    if not nav_manager:
        return jsonify({'success': False, 'error': 'Navigation not initialized'})
    
    data = request.get_json()
    destination = data.get('destination')
    
    if not destination:
        return jsonify({'success': False, 'error': 'No destination provided'})
    
    # Run async function in event loop
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    success = loop.run_until_complete(nav_manager.set_destination(destination))
    
    if success and nav_manager.current_route:
        route = nav_manager.current_route
        return jsonify({
            'success': True,
            'distance': round(route.get('distance', 0) / 1000, 1),
            'duration': round(route.get('duration', 0) / 60, 1)
        })
    else:
        return jsonify({'success': False, 'error': 'Route calculation failed'})

if __name__ == '__main__':
    import os
    mapbox_key = os.getenv('MAPBOX_API_KEY')
    if not mapbox_key:
        print("Please set MAPBOX_API_KEY environment variable")
        exit(1)
    
    init_navigation_manager(mapbox_key)
    app.run(host='0.0.0.0', port=8080, debug=True)
```

### Week 4: Basic Data Collection

#### 4.1 Simple Telemetry Logger
Create `telemetry_logger.py`:
```python
import json
import time
import csv
from datetime import datetime
from pathlib import Path
from typing import Dict, List

class TelemetryLogger:
    def __init__(self, log_dir: str = "/data/navigation_logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
    def log_navigation_event(self, event_type: str, data: Dict):
        """Log navigation events to JSON file"""
        timestamp = datetime.now().isoformat()
        log_entry = {
            "timestamp": timestamp,
            "event_type": event_type,
            "data": data
        }
        
        # Daily log files
        log_file = self.log_dir / f"nav_events_{datetime.now().strftime('%Y%m%d')}.jsonl"
        
        with open(log_file, 'a') as f:
            f.write(json.dumps(log_entry) + '\n')
    
    def log_gps_trace(self, coordinates: List[float], speed: float, heading: float):
        """Log GPS trace for route analysis"""
        timestamp = datetime.now().isoformat()
        
        # CSV format for easy analysis
        trace_file = self.log_dir / f"gps_trace_{datetime.now().strftime('%Y%m%d')}.csv"
        
        # Write header if file doesn't exist
        write_header = not trace_file.exists()
        
        with open(trace_file, 'a', newline='') as f:
            writer = csv.writer(f)
            if write_header:
                writer.writerow(['timestamp', 'longitude', 'latitude', 'speed', 'heading'])
            writer.writerow([timestamp, coordinates[0], coordinates[1], speed, heading])
    
    def get_daily_stats(self, date: str = None) -> Dict:
        """Get basic navigation statistics for a day"""
        if not date:
            date = datetime.now().strftime('%Y%m%d')
        
        log_file = self.log_dir / f"nav_events_{date}.jsonl"
        if not log_file.exists():
            return {}
        
        stats = {
            "total_routes": 0,
            "total_distance": 0,
            "total_duration": 0,
            "events": []
        }
        
        with open(log_file, 'r') as f:
            for line in f:
                try:
                    event = json.loads(line.strip())
                    stats["events"].append(event)
                    
                    if event["event_type"] == "route_started":
                        stats["total_routes"] += 1
                        stats["total_distance"] += event["data"].get("distance", 0)
                        stats["total_duration"] += event["data"].get("duration", 0)
                except:
                    continue
        
        return stats

# Global logger instance
logger = TelemetryLogger()

def log_route_started(route_data: Dict):
    """Log route start event"""
    logger.log_navigation_event("route_started", route_data)

def log_route_completed(route_data: Dict):
    """Log route completion event"""
    logger.log_navigation_event("route_completed", route_data)

def log_navigation_error(error_data: Dict):
    """Log navigation error"""
    logger.log_navigation_event("navigation_error", error_data)
```

## Phase 2: AWS Integration (Weeks 5-8)

### Week 5: AWS Infrastructure Setup

#### 5.1 AWS CDK Infrastructure
Create `aws_infrastructure.py`:
```python
from aws_cdk import (
    Stack,
    aws_iot as iot,
    aws_kinesis as kinesis,
    aws_lambda as lambda_,
    aws_dynamodb as dynamodb,
    aws_s3 as s3,
    aws_cognito as cognito,
    aws_appsync as appsync,
    RemovalPolicy
)
from constructs import Construct

class EOPNavigationStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # IoT Core for device connectivity
        self.iot_policy = iot.CfnPolicy(self, "EOPNavigationPolicy",
            policy_document={
                "Version": "2012-10-17",
                "Statement": [{
                    "Effect": "Allow",
                    "Action": ["iot:Connect", "iot:Publish", "iot:Subscribe", "iot:Receive"],
                    "Resource": "*"
                }]
            },
            policy_name="EOPNavigationPolicy"
        )

        # Kinesis stream for telemetry data
        self.telemetry_stream = kinesis.Stream(self, "NavigationTelemetryStream",
            stream_name="eop-navigation-telemetry",
            shard_count=1,
            retention_period=kinesis.RetentionPeriod.ONE_DAY
        )

        # DynamoDB table for navigation state
        self.navigation_table = dynamodb.Table(self, "NavigationStateTable",
            table_name="eop-navigation-state",
            partition_key=dynamodb.Attribute(
                name="vehicleId",
                type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="timestamp",
                type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.DESTROY
        )

        # S3 bucket for route history
        self.route_bucket = s3.Bucket(self, "RouteHistoryBucket",
            bucket_name="eop-route-history",
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            lifecycle_rules=[
                s3.LifecycleRule(
                    expiration_days=90,
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.GLACIER,
                            transition_after_days=30
                        )
                    ]
                )
            ]
        )

        # Cognito user pool for mobile app
        self.user_pool = cognito.UserPool(self, "EOPUserPool",
            user_pool_name="eop-users",
            self_sign_up_enabled=True,
            sign_in_aliases=cognito.SignInAliases(
                email=True,
                phone=True
            )
        )

        # AppSync API
        self.api = appsync.GraphqlApi(self, "EOPNavigationAPI",
            name="eop-navigation-api",
            schema=appsync.SchemaFile.from_asset("schema.graphql"),
            authorization_config=appsync.AuthorizationConfig(
                default_authorization=appsync.AuthorizationMode(
                    authorization_type=appsync.AuthorizationType.USER_POOL,
                    user_pool_config=appsync.UserPoolConfig(
                        user_pool=self.user_pool
                    )
                )
            )
        )
```

#### 5.2 AppSync Schema
Create `schema.graphql`:
```graphql
type Vehicle {
  id: ID!
  name: String!
  model: String!
  lastSeen: AWSDateTime
  navigationState: NavigationState
}

type NavigationState {
  vehicleId: ID!
  active: Boolean!
  destination: Destination
  currentStep: NavigationStep
  distanceRemaining: Float
  timeRemaining: Float
  timestamp: AWSDateTime!
}

type Destination {
  address: String!
  coordinates: [Float!]!
  bbox: [Float]
}

type NavigationStep {
  instruction: String!
  distance: Float!
  duration: Float!
  maneuver: String!
  coordinates: [Float!]!
}

type Mutation {
  setDestination(vehicleId: ID!, destination: String!): NavigationState
  cancelNavigation(vehicleId: ID!): NavigationState
}

type Query {
  getVehicleNavigation(vehicleId: ID!): NavigationState
  listVehicles: [Vehicle!]!
}

type Subscription {
  onNavigationUpdate(vehicleId: ID!): NavigationState
    @aws_subscribe(mutations: ["setDestination", "cancelNavigation"])
}
```

### Week 6: Lambda Functions

#### 6.1 Destination Handler Lambda
Create `lambda/destination_handler.py`:
```python
import json
import boto3
import os
from datetime import datetime
import requests

dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(os.environ['NAVIGATION_TABLE_NAME'])

MAPBOX_API_KEY = os.environ['MAPBOX_API_KEY']

def lambda_handler(event, context):
    """Handle destination setting requests"""
    print(f"Received event: {json.dumps(event)}")
    
    vehicle_id = event['arguments']['vehicleId']
    destination_input = event['arguments']['destination']
    
    try:
        # Geocode destination using Mapbox
        geocode_result = geocode_destination(destination_input)
        if not geocode_result:
            raise Exception("Failed to geocode destination")
        
        # Calculate route (simplified - would need current position)
        route_data = {
            "distance": 1000,  # meters
            "duration": 600,   # seconds
            "steps": [
                {
                    "instruction": f"Navigate to {geocode_result['address']}",
                    "distance": 1000,
                    "duration": 600,
                    "maneuver": "depart",
                    "coordinates": geocode_result['coordinates']
                }
            ]
        }
        
        # Update navigation state in DynamoDB
        navigation_state = {
            'vehicleId': vehicle_id,
            'timestamp': datetime.utcnow().isoformat(),
            'active': True,
            'destination': geocode_result,
            'currentStep': 0,
            'distanceRemaining': route_data['distance'],
            'timeRemaining': route_data['duration'],
            'routeData': route_data
        }
        
        table.put_item(Item=navigation_state)
        
        # Publish to IoT topic for device
        iot_client = boto3.client('iot-data')
        iot_client.publish(
            topic=f'eop/navigation/{vehicle_id}/destination',
            payload=json.dumps({
                'action': 'set_destination',
                'destination': geocode_result,
                'route': route_data
            })
        )
        
        return navigation_state
        
    except Exception as e:
        print(f"Error: {str(e)}")
        raise e

def geocode_destination(address: str) -> dict:
    """Geocode address using Mapbox API"""
    url = f"https://api.mapbox.com/geocoding/v5/mapbox.places/{address}.json"
    params = {
        "access_token": MAPBOX_API_KEY,
        "limit": 1,
        "types": "address,poi"
    }
    
    response = requests.get(url, params=params)
    if response.status_code == 200:
        data = response.json()
        if data["features"]:
            feature = data["features"][0]
            return {
                "address": feature["place_name"],
                "coordinates": feature["geometry"]["coordinates"],
                "bbox": feature.get("bbox", None)
            }
    return None
```

#### 6.2 Telemetry Processor Lambda
Create `lambda/telemetry_processor.py`:
```python
import json
import boto3
import os
from datetime import datetime

dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(os.environ['NAVIGATION_TABLE_NAME'])

def lambda_handler(event, context):
    """Process navigation telemetry data from Kinesis"""
    print(f"Processing {len(event['Records'])} telemetry records")
    
    for record in event['Records']:
        # Decode Kinesis data
        payload = json.loads(json.loads(record['body'])['data'])
        
        vehicle_id = payload['vehicleId']
        timestamp = payload['timestamp']
        gps_coords = payload['gps']
        speed = payload.get('speed', 0)
        
        # Update vehicle position and calculate remaining distance
        try:
            # Get current navigation state
            response = table.get_item(
                Key={
                    'vehicleId': vehicle_id,
                    'timestamp': timestamp
                }
            )
            
            if 'Item' in response and response['Item'].get('active', False):
                nav_state = response['Item']
                
                # Calculate distance to destination (simplified)
                destination_coords = nav_state['destination']['coordinates']
                current_coords = gps_coords
                
                # Update distance remaining (would use proper distance calculation)
                distance_remaining = nav_state.get('distanceRemaining', 0) - (speed * 0.1)  # Rough estimate
                
                if distance_remaining <= 50:  # 50 meters threshold
                    # Destination reached
                    table.update_item(
                        Key={'vehicleId': vehicle_id, 'timestamp': timestamp},
                        UpdateExpression="SET active = :false, distanceRemaining = :zero",
                        ExpressionAttributeValues={':false': False, ':zero': 0}
                    )
                else:
                    # Update distance remaining
                    table.update_item(
                        Key={'vehicleId': vehicle_id, 'timestamp': timestamp},
                        UpdateExpression="SET distanceRemaining = :dist",
                        ExpressionAttributeValues={':dist': distance_remaining}
                    )
                    
        except Exception as e:
            print(f"Error processing telemetry for vehicle {vehicle_id}: {str(e)}")
            continue
    
    return {'statusCode': 200, 'body': 'Processed successfully'}
```

### Week 7: Mobile App Integration

#### 7.1 React Native App Structure
Create `mobile_app/App.js`:
```javascript
import React, { useState, useEffect } from 'react';
import {
  SafeAreaView,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
  Alert,
  ScrollView
} from 'react-native';
import Voice from '@react-native-voice/voice';
import { Amplify, API, graphqlOperation } from 'aws-amplify';
import { withAuthenticator } from 'aws-amplify-react-native';

// GraphQL operations
const setDestination = `mutation SetDestination($vehicleId: ID!, $destination: String!) {
  setDestination(vehicleId: $vehicleId, destination: $destination) {
    vehicleId
    active
    destination {
      address
      coordinates
    }
    distanceRemaining
    timeRemaining
  }
}`;

const onNavigationUpdate = `subscription OnNavigationUpdate($vehicleId: ID!) {
  onNavigationUpdate(vehicleId: $vehicleId) {
    vehicleId
    active
    destination {
      address
      coordinates
    }
    currentStep {
      instruction
      distance
      duration
      maneuver
    }
    distanceRemaining
    timeRemaining
  }
}`;

const App = () => {
  const [destination, setDestination] = useState('');
  const [isListening, setIsListening] = useState(false);
  const [navigationState, setNavigationState] = useState(null);
  const [vehicleId, setVehicleId] = useState('test-vehicle-1');

  useEffect(() => {
    // Configure voice recognition
    Voice.onSpeechStart = onSpeechStart;
    Voice.onSpeechEnd = onSpeechEnd;
    Voice.onSpeechResults = onSpeechResults;
    Voice.onSpeechError = onSpeechError;

    // Subscribe to navigation updates
    const subscription = API.graphql(
      graphqlOperation(onNavigationUpdate, { vehicleId })
    ).subscribe({
      next: ({ value }) => {
        setNavigationState(value.data.onNavigationUpdate);
      },
      error: (error) => console.warn(error)
    });

    return () => {
      Voice.destroy().then(Voice.removeAllListeners);
      subscription.unsubscribe();
    };
  }, [vehicleId]);

  const onSpeechStart = (e) => {
    setIsListening(true);
  };

  const onSpeechEnd = (e) => {
    setIsListening(false);
  };

  const onSpeechResults = (e) => {
    if (e.value && e.value.length > 0) {
      setDestination(e.value[0]);
    }
  };

  const onSpeechError = (e) => {
    setIsListening(false);
    Alert.alert('Voice Error', 'Could not recognize speech');
  };

  const startVoiceRecognition = async () => {
    try {
      await Voice.start('en-US');
    } catch (e) {
      console.error(e);
    }
  };

  const stopVoiceRecognition = async () => {
    try {
      await Voice.stop();
    } catch (e) {
      console.error(e);
    }
  };

  const handleNavigate = async () => {
    if (!destination.trim()) {
      Alert.alert('Error', 'Please enter a destination');
      return;
    }

    try {
      const result = await API.graphql(
        graphqlOperation(setDestination, {
          vehicleId: vehicleId,
          destination: destination.trim()
        })
      );

      const navData = result.data.setDestination;
      setNavigationState(navData);
      Alert.alert('Success', 'Navigation started!');
    } catch (error) {
      console.error('Navigation error:', error);
      Alert.alert('Error', 'Failed to start navigation');
    }
  };

  const renderNavigationStatus = () => {
    if (!navigationState) return null;

    return (
      <View style={styles.statusContainer}>
        <Text style={styles.statusTitle}>Navigation Status</Text>
        {navigationState.active ? (
          <View>
            <Text>Destination: {navigationState.destination?.address}</Text>
            <Text>Distance Remaining: {Math.round(navigationState.distanceRemaining / 1000)} km</Text>
            <Text>Time Remaining: {Math.round(navigationState.timeRemaining / 60)} min</Text>
            {navigationState.currentStep && (
              <View style={styles.currentStep}>
                <Text style={styles.instruction}>
                  {navigationState.currentStep.instruction}
                </Text>
                <Text>Next maneuver: {navigationState.currentStep.maneuver}</Text>
              </View>
            )}
          </View>
        ) : (
          <Text>No active navigation</Text>
        )}
      </View>
    );
  };

  return (
    <SafeAreaView style={styles.container}>
      <ScrollView contentInsetAdjustmentBehavior="automatic">
        <View style={styles.header}>
          <Text style={styles.title}>EOP Navigation</Text>
        </View>

        <View style={styles.inputContainer}>
          <TextInput
            style={styles.input}
            placeholder="Enter destination or use voice"
            value={destination}
            onChangeText={setDestination}
            multiline
          />
          
          <TouchableOpacity
            style={[styles.voiceButton, isListening && styles.listeningButton]}
            onPress={isListening ? stopVoiceRecognition : startVoiceRecognition}
          >
            <Text style={styles.buttonText}>
              {isListening ? 'Stop Voice' : 'Start Voice'}
            </Text>
          </TouchableOpacity>

          <TouchableOpacity
            style={styles.navigateButton}
            onPress={handleNavigate}
          >
            <Text style={styles.buttonText}>Start Navigation</Text>
          </TouchableOpacity>
        </View>

        {renderNavigationStatus()}
      </ScrollView>
    </SafeAreaView>
  );
};

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#f5f5f5',
  },
  header: {
    padding: 20,
    backgroundColor: '#4CAF50',
  },
  title: {
    fontSize: 24,
    fontWeight: 'bold',
    color: 'white',
    textAlign: 'center',
  },
  inputContainer: {
    padding: 20,
  },
  input: {
    borderWidth: 1,
    borderColor: '#ddd',
    borderRadius: 8,
    padding: 12,
    marginBottom: 10,
    backgroundColor: 'white',
  },
  voiceButton: {
    backgroundColor: '#2196F3',
    padding: 15,
    borderRadius: 8,
    marginBottom: 10,
  },
  listeningButton: {
    backgroundColor: '#FF5722',
  },
  navigateButton: {
    backgroundColor: '#4CAF50',
    padding: 15,
    borderRadius: 8,
  },
  buttonText: {
    color: 'white',
    textAlign: 'center',
    fontWeight: 'bold',
    fontSize: 16,
  },
  statusContainer: {
    backgroundColor: 'white',
    margin: 20,
    padding: 15,
    borderRadius: 8,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.1,
    shadowRadius: 4,
    elevation: 3,
  },
  statusTitle: {
    fontSize: 18,
    fontWeight: 'bold',
    marginBottom: 10,
  },
  currentStep: {
    marginTop: 10,
    padding: 10,
    backgroundColor: '#f0f0f0',
    borderRadius: 5,
  },
  instruction: {
    fontSize: 16,
    fontWeight: 'bold',
    marginBottom: 5,
  },
});

export default withAuthenticator(App);
```

### Week 8: Grafana Dashboard Setup

#### 8.1 Docker Compose for Grafana
Create `docker-compose.yml`:
```yaml
version: '3.8'

services:
  grafana:
    image: grafana/grafana:latest
    container_name: eop-grafana
    ports:
      - "3000:3000"
    environment:
      - GF_SECURITY_ADMIN_PASSWORD=admin123
      - GF_INSTALL_PLUGINS=grafana-dynamodb-datasource
    volumes:
      - grafana-storage:/var/lib/grafana
      - ./grafana/provisioning:/etc/grafana/provisioning
    depends_on:
      - prometheus

  prometheus:
    image: prom/prometheus:latest
    container_name: eop-prometheus
    ports:
      - "9090:9090"
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml
      - prometheus-storage:/prometheus

  cloudwatch-exporter:
    image: prom/cloudwatch-exporter:latest
    container_name: eop-cloudwatch
    ports:
      - "9106:9106"
    volumes:
      - ./cloudwatch-config.yml:/config/config.yml
    command: ["--config.file=/config/config.yml"]

volumes:
  grafana-storage:
  prometheus-storage:
```

#### 8.2 Grafana Dashboard Configuration
Create `grafana/provisioning/dashboards/eop-navigation.json`:
```json
{
  "dashboard": {
    "id": null,
    "title": "EOP Navigation Dashboard",
    "tags": ["navigation", "eop"],
    "timezone": "browser",
    "panels": [
      {
        "id": 1,
        "title": "Active Navigation Sessions",
        "type": "stat",
        "targets": [
          {
            "datasource": {
              "type": "dynamodb",
              "uid": "dynamodb-datasource"
            },
            "tableName": "eop-navigation-state",
            "operation": "Scan",
            "filterExpression": "active = :active",
            "expressionAttributeValues": {
              ":active": { "BOOL": true }
            }
          }
        ],
        "fieldConfig": {
          "defaults": {
            "color": {
              "mode": "palette-classic"
            },
            "custom": {
              "axisLabel": "",
              "axisPlacement": "auto",
              "barAlignment": 0,
              "drawStyle": "line",
              "fillOpacity": 10,
              "gradientMode": "none",
              "hideFrom": {
                "legend": false,
                "tooltip": false,
                "vis": false
              },
              "lineInterpolation": "linear",
              "lineWidth": 1,
              "pointSize": 5,
              "scaleDistribution": {
                "type": "linear"
              },
              "showPoints": "never",
              "spanNulls": false,
              "stacking": {
                "group": "A",
                "mode": "none"
              },
              "thresholdsStyle": {
                "mode": "off"
              }
            },
            "mappings": [],
            "thresholds": {
              "mode": "absolute",
              "steps": [
                {
                  "color": "green",
                  "value": null
                },
                {
                  "color": "red",
                  "value": 80
                }
              ]
            },
            "unit": "short"
          },
          "overrides": []
        },
        "gridPos": {
          "h": 8,
          "w": 12,
          "x": 0,
          "y": 0
        }
      },
      {
        "id": 2,
        "title": "Average Route Distance",
        "type": "stat",
        "targets": [
          {
            "datasource": {
              "type": "cloudwatch",
              "uid": "cloudwatch-datasource"
            },
            "namespace": "EOP/Navigation",
            "metricName": "AverageRouteDistance",
            "statistic": "Average",
            "period": "300"
          }
        ],
        "fieldConfig": {
          "defaults": {
            "unit": "km",
            "color": {
              "mode": "thresholds"
            },
            "thresholds": {
              "steps": [
                {
                  "color": "blue",
                  "value": null
                }
              ]
            }
          }
        },
        "gridPos": {
          "h": 8,
          "w": 12,
          "x": 12,
          "y": 0
        }
      },
      {
        "id": 3,
        "title": "Navigation Events Timeline",
        "type": "timeseries",
        "targets": [
          {
            "datasource": {
              "type": "cloudwatch",
              "uid": "cloudwatch-datasource"
            },
            "namespace": "EOP/Navigation",
            "metricName": "NavigationEvents",
            "statistic": "Sum",
            "period": "60"
          }
        ],
        "fieldConfig": {
          "defaults": {
            "custom": {
              "drawStyle": "line",
              "fillOpacity": 20,
              "lineWidth": 2
            },
            "unit": "short",
            "color": {
              "mode": "palette-classic"
            }
          }
        },
        "gridPos": {
          "h": 8,
          "w": 24,
          "x": 0,
          "y": 8
        }
      }
    ],
    "time": {
      "from": "now-1h",
      "to": "now"
    },
    "refresh": "5s"
  }
}
```

## Phase 3: Production Deployment (Weeks 9-12)

### Week 9: Security & Authentication

#### 9.1 Enhanced Security Configuration
Create `security_config.py`:
```python
import os
import boto3
from cryptography.fernet import Fernet
import jwt
from datetime import datetime, timedelta

class NavigationSecurity:
    def __init__(self):
        self.kms_client = boto3.client('kms')
        self.secrets_client = boto3.client('secretsmanager')
        
    def encrypt_api_key(self, api_key: str) -> str:
        """Encrypt API key using KMS"""
        response = self.kms_client.encrypt(
            KeyId=os.environ['KMS_KEY_ID'],
            Plaintext=api_key.encode()
        )
        return response['CiphertextBlob'].hex()
    
    def decrypt_api_key(self, encrypted_key: str) -> str:
        """Decrypt API key using KMS"""
        response = self.kms_client.decrypt(
            CiphertextBlob=bytes.fromhex(encrypted_key)
        )
        return response['Plaintext'].decode()
    
    def generate_vehicle_token(self, vehicle_id: str) -> str:
        """Generate JWT token for vehicle authentication"""
        payload = {
            'vehicleId': vehicle_id,
            'exp': datetime.utcnow() + timedelta(hours=24),
            'iat': datetime.utcnow()
        }
        
        secret = self.secrets_client.get_secret_value(
            SecretId=os.environ['JWT_SECRET_ARN']
        )['SecretString']
        
        return jwt.encode(payload, secret, algorithm='HS256')
    
    def validate_vehicle_token(self, token: str) -> dict:
        """Validate JWT token"""
        try:
            secret = self.secrets_client.get_secret_value(
                SecretId=os.environ['JWT_SECRET_ARN']
            )['SecretString']
            
            payload = jwt.decode(token, secret, algorithms=['HS256'])
            return payload
        except jwt.ExpiredSignatureError:
            raise Exception("Token has expired")
        except jwt.InvalidTokenError:
            raise Exception("Invalid token")

# Usage example
security = NavigationSecurity()
```

### Week 10: Performance Optimization

#### 10.1 RK3588 NPU Optimization
Create `npu_optimizer.py`:
```python
import numpy as np
from rknn.api import RKNN
import onnxruntime as ort

class NPUOptimizer:
    def __init__(self):
        self.rknn = RKNN()
        self.session = None
        
    def optimize_route_model(self, onnx_model_path: str) -> str:
        """Convert and optimize route prediction model for RK3588 NPU"""
        print("Converting ONNX model to RKNN format...")
        
        # Configure RKNN
        self.rknn.config(
            target_platform='rk3588',
            optimize_level=3,
            quantize_dtype='int8'
        )
        
        # Load ONNX model
        ret = self.rknn.load_onnx(model=onnx_model_path)
        if ret != 0:
            raise Exception(f"Failed to load ONNX model: {ret}")
        
        # Build RKNN model
        ret = self.rknn.build(do_quantization=True, dataset='dataset.txt')
        if ret != 0:
            raise Exception(f"Failed to build RKNN model: {ret}")
        
        # Export RKNN model
        output_path = onnx_model_path.replace('.onnx', '_rk3588.rknn')
        ret = self.rknn.export_rknn(output_path)
        if ret != 0:
            raise Exception(f"Failed to export RKNN model: {ret}")
        
        print(f"RKNN model saved to {output_path}")
        return output_path
    
    def predict_route_optimization(self, route_features: np.ndarray) -> np.ndarray:
        """Use NPU for route optimization prediction"""
        if not self.session:
            # Initialize RKNN runtime
            ret = self.rknn.init_runtime()
            if ret != 0:
                raise Exception(f"Failed to initialize RKNN runtime: {ret}")
            self.session = True
        
        # Run inference on NPU
        outputs = self.rknn.inference(inputs=[route_features])
        return outputs[0]
    
    def benchmark_performance(self, model_path: str, test_data: np.ndarray) -> dict:
        """Benchmark model performance on RK3588"""
        import time
        
        # CPU inference (ONNX)
        cpu_session = ort.InferenceSession(model_path.replace('_rk3588.rknn', '.onnx'))
        input_name = cpu_session.get_inputs()[0].name
        
        start_time = time.time()
        for _ in range(100):
            cpu_output = cpu_session.run(None, {input_name: test_data})[0]
        cpu_time = (time.time() - start_time) / 100
        
        # NPU inference (RKNN)
        self.rknn.load_rknn(model_path)
        self.rknn.init_runtime()
        
        start_time = time.time()
        for _ in range(100):
            npu_output = self.rknn.inference(inputs=[test_data])[0]
        npu_time = (time.time() - start_time) / 100
        
        return {
            'cpu_inference_time': cpu_time,
            'npu_inference_time': npu_time,
            'speedup': cpu_time / npu_time,
            'outputs_match': np.allclose(cpu_output, npu_output, rtol=1e-3)
        }

# Usage
optimizer = NPUOptimizer()
```

### Week 11: Testing & Validation

#### 11.1 Integration Tests
Create `tests/test_navigation_integration.py`:
```python
import pytest
import asyncio
import json
from unittest.mock import Mock, patch
from selfdrive.navigation.navigation_manager import NavigationManager

class TestNavigationIntegration:
    @pytest.fixture
    def navigation_manager(self):
        with patch.dict('os.environ', {'MAPBOX_API_KEY': 'test_key'}):
            return NavigationManager('test_key')
    
    @pytest.mark.asyncio
    async def test_destination_setting(self, navigation_manager):
        """Test destination setting functionality"""
        with patch.object(navigation_manager.mapbox, 'geocode_address') as mock_geocode:
            mock_geocode.return_value = {
                "address": "123 Test Street, Test City",
                "coordinates": [-122.4194, 37.7749],
                "bbox": None
            }
            
            with patch.object(navigation_manager.mapbox, 'calculate_route') as mock_route:
                mock_route.return_value = {
                    "routes": [{
                        "distance": 1000,
                        "duration": 600,
                        "legs": [{
                            "steps": [{
                                "maneuver": {"instruction": "Head north"},
                                "distance": 1000,
                                "duration": 600
                            }]
                        }]
                    }]
                }
                
                result = await navigation_manager.set_destination("123 Test Street")
                assert result is True
                assert navigation_manager.destination is not None
                assert navigation_manager.current_route is not None
    
    @pytest.mark.asyncio
    async def test_route_calculation_failure(self, navigation_manager):
        """Test route calculation failure handling"""
        with patch.object(navigation_manager.mapbox, 'geocode_address') as mock_geocode:
            mock_geocode.return_value = None
            
            result = await navigation_manager.set_destination("Invalid Address")
            assert result is False
            assert navigation_manager.destination is None
    
    def test_position_update(self, navigation_manager):
        """Test GPS position updates"""
        test_coords = [-122.4194, 37.7749]
        navigation_manager.update_position(test_coords)
        assert navigation_manager.current_position == test_coords
    
    def test_next_instruction(self, navigation_manager):
        """Test next navigation instruction retrieval"""
        # Mock current route
        navigation_manager.current_route = {
            "legs": [{
                "steps": [{
                    "maneuver": {"instruction": "Turn left"},
                    "distance": 500,
                    "duration": 300
                }]
            }]
        }
        
        instruction = navigation_manager.get_next_instruction()
        assert instruction is not None
        assert instruction["instruction"] == "Turn left"
        assert instruction["distance"] == 500
        assert instruction["duration"] == 300

@pytest.mark.asyncio
async def test_navigation_daemon():
    """Test navigation daemon integration"""
    with patch('selfdrive.navigation.navigationd.messaging') as mock_messaging:
        # Mock messaging system
        mock_pm = Mock()
        mock_sm = Mock()
        mock_messaging.PubMaster.return_value = mock_pm
        mock_messaging.SubMaster.return_value = mock_sm
        
        # Mock params
        with patch('selfdrive.navigation.navigationd.Params') as mock_params:
            mock_params_instance = Mock()
            mock_params_instance.get.return_value = 'test_mapbox_key'
            mock_params.return_value = mock_params_instance
            
            from selfdrive.navigation.navigationd import NavigationDaemon
            
            daemon = NavigationDaemon()
            
            # Test navigation state update
            await daemon.update_navigation_state()
            
            # Verify message was sent
            mock_pm.send.assert_called_once()
            call_args = mock_pm.send.call_args[0]
            assert call_args[0] == 'navigationState'

if __name__ == "__main__":
    pytest.main([__file__, "-v"])
```

### Week 12: Deployment & Monitoring

#### 12.1 Production Deployment Script
Create `deploy_production.sh`:
```bash
#!/bin/bash

set -e

echo "🚀 EnhancedOpenpilot Navigation Production Deployment"
echo "=================================================="

# Configuration
AWS_REGION="us-west-2"
STACK_NAME="eop-navigation-prod"
ENVIRONMENT="production"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check prerequisites
check_prerequisites() {
    log_info "Checking prerequisites..."
    
    # Check AWS CLI
    if ! command -v aws &> /dev/null; then
        log_error "AWS CLI is not installed"
        exit 1
    fi
    
    # Check Node.js
    if ! command -v node &> /dev/null; then
        log_error "Node.js is not installed"
        exit 1
    fi
    
    # Check Python
    if ! command -v python3 &> /dev/null; then
        log_error "Python 3 is not installed"
        exit 1
    fi
    
    # Check AWS credentials
    if ! aws sts get-caller-identity &> /dev/null; then
        log_error "AWS credentials are not configured"
        exit 1
    fi
    
    log_info "All prerequisites satisfied"
}

# Deploy AWS infrastructure
deploy_infrastructure() {
    log_info "Deploying AWS infrastructure..."
    
    cd aws_cdk
    npm install
    
    # Bootstrap CDK if needed
    if ! aws cloudformation describe-stacks --stack-name CDKToolkit &> /dev/null; then
        log_info "Bootstrapping CDK..."
        npx cdk bootstrap
    fi
    
    # Deploy stack
    npx cdk deploy --all --require-approval never
    
    # Get stack outputs
    STACK_OUTPUTS=$(aws cloudformation describe-stacks \
        --stack-name $STACK_NAME \
        --query 'Stacks[0].Outputs' \
        --output json)
    
    # Extract important values
    API_ENDPOINT=$(echo $STACK_OUTPUTS | jq -r '.[] | select(.OutputKey=="GraphQLEndpoint") | .OutputValue')
    IOT_ENDPOINT=$(echo $STACK_OUTPUTS | jq -r '.[] | select(.OutputKey=="IoTEndpoint") | .OutputValue')
    COGNITO_POOL_ID=$(echo $STACK_OUTPUTS | jq -r '.[] | select(.OutputKey=="UserPoolId") | .OutputValue')
    
    log_info "Infrastructure deployed successfully"
    log_info "API Endpoint: $API_ENDPOINT"
    log_info "IoT Endpoint: $IOT_ENDPOINT"
}

# Deploy mobile app
deploy_mobile_app() {
    log_info "Building mobile app..."
    
    cd mobile_app
    npm install
    
    # Update AppSync configuration
    cat > src/aws-exports.js << EOF
const awsmobile = {
    "aws_project_region": "$AWS_REGION",
    "aws_appsync_graphqlEndpoint": "$API_ENDPOINT",
    "aws_appsync_region": "$AWS_REGION",
    "aws_appsync_authenticationType": "AMAZON_COGNITO_USER_POOLS",
    "aws_cognito_region": "$AWS_REGION",
    "aws_user_pools_id": "$COGNITO_POOL_ID",
    "aws_user_pools_web_client_id": "$(aws cognito-idp list-user-pool-clients --user-pool-id $COGNITO_POOL_ID --query 'UserPoolClients[0].ClientId' --output text)"
};

export default awsmobile;
EOF
    
    # Build app
    npm run build
    
    # Deploy to app store (simplified - would use actual deployment tools)
    log_info "Mobile app built successfully"
}

# Deploy EOP device code
deploy_device_code() {
    log_info "Deploying device code..."
    
    # Update configuration with AWS endpoints
    cat > selfdrive/navigation/aws_config.py << EOF
# AWS Configuration for EOP Navigation
AWS_REGION = "$AWS_REGION"
IOT_ENDPOINT = "$IOT_ENDPOINT"
API_ENDPOINT = "$API_ENDPOINT"
COGNITO_POOL_ID = "$COGNITO_POOL_ID"

# IoT Certificate paths (would be generated per device)
IOT_CERT_PATH = "/persist/aws/iot-certificate.pem.crt"
IOT_KEY_PATH = "/persist/aws/iot-private.pem.key"
IOT_ROOT_CA_PATH = "/persist/aws/Amazon-root-CA-1.pem"
EOF
    
    # Build and test
    scons -u -j$(nproc) selfdrive/navigation
    
    log_info "Device code deployed successfully"
}

# Setup monitoring
setup_monitoring() {
    log_info "Setting up monitoring..."
    
    # Deploy Grafana
    docker-compose up -d
    
    # Configure CloudWatch alarms
    aws cloudwatch put-metric-alarm \
        --alarm-name "EOPNavigation-HighErrorRate" \
        --alarm-description "High error rate in navigation API" \
        --metric-name "4XXError" \
        --namespace "AWS/ApiGateway" \
        --statistic "Sum" \
        --period 300 \
        --threshold 10 \
        --comparison-operator "GreaterThanThreshold" \
        --evaluation-periods 1 \
        --alarm-actions "arn:aws:sns:us-west-2:123456789012:EOPAlerts"
    
    log_info "Monitoring setup completed"
}

# Run tests
run_tests() {
    log_info "Running integration tests..."
    
    cd tests
    python -m pytest test_navigation_integration.py -v
    
    log_info "Tests completed"
}

# Main deployment flow
main() {
    log_info "Starting EOP Navigation production deployment..."
    
    check_prerequisites
    deploy_infrastructure
    deploy_mobile_app
    deploy_device_code
    setup_monitoring
    run_tests
    
    log_info "🎉 Deployment completed successfully!"
    log_info ""
    log_info "Next steps:"
    log_info "1. Configure Mapbox API keys in AWS Secrets Manager"
    log_info "2. Test mobile app with real vehicle"
    log_info "3. Monitor Grafana dashboard at http://localhost:3000"
    log_info "4. Set up additional vehicles using the same infrastructure"
    log_info ""
    log_info "For support, check the logs and monitoring dashboards."
}

# Run main function
main "$@"
```

## Quick Start Commands

### 1. Initial Setup (Week 1)
```bash
# Set up environment
export MAPBOX_API_KEY="your_mapbox_key_here"

# Install dependencies
pip install mapbox-sdk-python flask aiohttp

# Start web interface
python selfdrive/navigation/web_server.py

# Access at http://localhost:8080
```

### 2. AWS Integration (Week 5)
```bash
# Install CDK
npm install -g aws-cdk

# Deploy infrastructure
cd aws_cdk
npm install
npx cdk deploy --all

# Configure mobile app
cd mobile_app
npm install
npm run android  # or npm run ios
```

### 3. Monitoring Setup (Week 8)
```bash
# Start Grafana
docker-compose up -d

# Access dashboards
# Grafana: http://localhost:3000 (admin/admin123)
# Prometheus: http://localhost:9090
```

### 4. Production Deployment (Week 12)
```bash
# Run full deployment
./deploy_production.sh

# Monitor deployment
aws cloudformation describe-stack-events --stack-name eop-navigation-prod

# Check logs
aws logs tail /aws/lambda/eop-navigation-destination-handler --follow
```

## Cost Monitoring

### Set up cost alerts
```bash
# Create billing alarm
aws cloudwatch put-metric-alarm \
    --alarm-name "EOPNavigation-MonthlyBudget" \
    --alarm-description "Monthly cost budget alert" \
    --metric-name "EstimatedCharges" \
    --namespace "AWS/Billing" \
    --statistic "Maximum" \
    --period 86400 \
    --threshold 200 \
    --comparison-operator "GreaterThanThreshold" \
    --evaluation-periods 1 \
    --alarm-actions "arn:aws:sns:us-west-2:123456789012:EOPBillingAlerts"
```

## Scaling Considerations

### Auto-scaling configuration
- Kinesis shards: Start with 1, scale based on throughput
- Lambda concurrency: Set reserved concurrency limits
- DynamoDB: Enable auto-scaling for read/write capacity
- IoT Core: Use device registry for large fleets

### Performance optimization
- Cache frequently accessed data in DynamoDB
- Use CloudFront for static content delivery
- Implement connection pooling for database access
- Use batch operations for bulk data processing

This implementation plan provides a complete roadmap from backyard development to production deployment, with clear milestones and practical code examples for each phase.