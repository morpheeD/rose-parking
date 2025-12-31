"""
Flask application for parking management system.
Provides REST API and WebSocket for real-time updates.
"""

import eventlet
eventlet.monkey_patch()

from flask import Flask, render_template, jsonify, request, Response
from flask_socketio import SocketIO, emit
from flask_cors import CORS
import threading
import time
import json
import cv2
import numpy as np
import queue
from datetime import datetime

from database import Database
from detector import VehicleDetector
from tracker import VehicleTracker
from camera import Camera
from platform_detector import PlatformDetector

app = Flask(__name__)
app.config['SECRET_KEY'] = 'parking-secret-key-change-in-production'
CORS(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='eventlet')

# Global instances
db = Database()
running = False
event_queue = queue.Queue()
db_worker_thread = None

# Dictionary to hold all parking/camera processing objects
# Structure: { parking_id: { 'tracker': VehicleTracker, 'cameras': { camera_id: {...} } } }
parking_systems = {}
parking_systems_lock = threading.Lock()

# Load configuration from file
def load_config():
    """Load configuration from config.json with platform-specific overrides."""
    with open('config.json', 'r') as f:
        base_config = json.load(f)
    
    # Detect platform and get platform-specific config
    platform = PlatformDetector.detect_platform()
    config = PlatformDetector.get_platform_config(base_config, platform)
    
    print("\n" + "="*60)
    print("PLATFORM DETECTION")
    print("="*60)
    platform_info = PlatformDetector.get_platform_info()
    for key, value in platform_info.items():
        print(f"{key.capitalize()}: {value}")
    print("="*60 + "\n")
    
    return config, platform

CONFIG, DETECTED_PLATFORM = load_config()

def db_worker():
    """Worker thread to handle database operations asynchronously."""
    global running, db
    print("Starting database worker thread...")

    while running:
        try:
            event_data = event_queue.get(timeout=1.0)
            db.log_event(
                event_type=event_data['type'],
                vehicle_id=event_data['vehicle_id'],
                current_count=event_data['count'],
                parking_id=event_data['parking_id']
            )
            event_queue.task_done()
        except queue.Empty:
            continue
        except Exception as e:
            print(f"Error in DB worker: {e}")
            time.sleep(1)

def process_camera_frames(detector, tracker, camera, parking_id, camera_id):
    """Main processing loop for a single camera (runs in thread)."""
    global running, parking_systems, parking_systems_lock, event_queue

    while running:
        try:
            frame = camera.get_frame()
            if frame is None:
                time.sleep(0.1)
                continue

            detections = detector.detect(frame)
            tracked_objects, events = tracker.update(detections)

            # Annotate frame for video stream
            annotated_frame = annotate_frame(frame.copy(), detections, tracked_objects, events, tracker)
            with parking_systems_lock:
                if parking_id in parking_systems and camera_id in parking_systems[parking_id]['cameras']:
                    parking_systems[parking_id]['cameras'][camera_id]['latest_annotated_frame'] = annotated_frame

            # Process events
            for event in events:
                event['parking_id'] = parking_id
                event_queue.put(event)
                
                stats = get_current_stats(parking_id)
                if stats:
                    # TODO: Use a parking-specific namespace, e.g., /parking/{parking_id}
                    socketio.emit('parking_update', stats, namespace='/')
                
                print(f"Event: {event['type'].upper()} | Parking: {parking_id} | Cam: {camera_id} | Vehicle: {event['vehicle_id']} | P-Count: {event['count']}")

            time.sleep(0.05)
        except Exception as e:
            print(f"Error in processing loop for camera {camera_id} (Parking {parking_id}): {e}")
            import traceback
            traceback.print_exc()
            time.sleep(1)


def initialize_parkings():
    """Initialize all parkings and cameras from the database."""
    global running, parking_systems, parking_systems_lock, db_worker_thread
    print("Initializing parking management systems...")

    detection_config = CONFIG.get('detection', {})
    tracking_config = CONFIG.get('tracking', {})
    camera_default_config = CONFIG.get('camera', {})
    simulation_mode = CONFIG.get('simulation_mode', False)

    # 1. Initialize a single shared detector
    print("Loading shared YOLO model...")
    model_name = detection_config.get('model', 'yolov8n.pt')
    conf_threshold = detection_config.get('confidence_threshold', 0.5)
    detector = VehicleDetector(model_name=model_name, conf_threshold=conf_threshold)

    # 2. Get all parkings from DB
    parkings = db.get_parkings()
    if not parkings:
        print("\n" + "="*60)
        print("!! WARNING: No parkings found in the database.")
        print("!! Please add a parking and cameras using a management script.")
        print("="*60 + "\n")
        return

    for parking in parkings:
        parking_id = parking['id']
        print(f"\n--- Initializing Parking ID: {parking_id} ({parking['name']}) ---")

        with parking_systems_lock:
            parking_systems[parking_id] = {
                'name': parking['name'],
                'max_capacity': parking['max_capacity'],
                'tracker': None,
                'cameras': {}
            }

        # 3. Initialize a tracker for the parking (shared by its cameras)
        # TODO: Tracking configuration (lines, etc.) should be per-camera in the DB.
        camera_height = camera_default_config.get('height', 480)
        entry_line = int(camera_height * tracking_config.get('entry_line_ratio', 0.3))
        exit_line = int(camera_height * tracking_config.get('exit_line_ratio', 0.7))

        initial_occupancy_pct = CONFIG.get('parking', {}).get('initial_occupancy_percent', 0)
        initial_count = int(parking['max_capacity'] * initial_occupancy_pct / 100)

        tracker = VehicleTracker(
            entry_line=entry_line, exit_line=exit_line,
            max_disappeared=tracking_config.get('max_disappeared_frames', 30),
            initial_count=initial_count
        )
        with parking_systems_lock:
            parking_systems[parking_id]['tracker'] = tracker

        # 4. Get and initialize cameras for this parking
        cameras = db.get_cameras_for_parking(parking_id)
        if not cameras:
            print(f"WARNING: No cameras found for parking '{parking['name']}'.")
            continue

        for cam_config in cameras:
            camera_id = cam_config['id']
            camera_source_str = cam_config['source']

            try:
                camera_source = int(camera_source_str)
            except (ValueError, TypeError):
                camera_source = camera_source_str

            print(f"  -> Starting camera ID: {camera_id} ({cam_config['name']}) at source: {camera_source}")

            # TODO: Camera resolution should be per-camera in the DB.
            camera_instance = Camera(
                source=camera_source,
                width=camera_default_config.get('width', 640),
                height=camera_default_config.get('height', 480),
                fps=camera_default_config.get('fps', 10),
                simulation_mode=simulation_mode
            )
            camera_instance.start()

            # 5. Start a processing thread for the camera
            thread = threading.Thread(
                target=process_camera_frames,
                args=(detector, tracker, camera_instance, parking_id, camera_id),
                daemon=True
            )
            thread.start()

            with parking_systems_lock:
                parking_systems[parking_id]['cameras'][camera_id] = {
                    'name': cam_config['name'],
                    'instance': camera_instance,
                    'thread': thread,
                    'latest_annotated_frame': None
                }

    running = True

    # Start the single DB worker thread
    db_worker_thread = threading.Thread(target=db_worker, daemon=True)
    db_worker_thread.start()

    print("\n✓ All parking systems initialized successfully!")

def annotate_frame(frame, detections, tracked_objects, events, tracker):
    """
    Annotate frame with detection boxes, IDs, and events.
    
    Args:
        frame: Original frame
        detections: List of detections
        tracked_objects: Dict of tracked objects {id: center}
        events: List of events that occurred
    
    Returns:
        Annotated frame
    """
    output = frame.copy()
    height, width = output.shape[:2]
    
    # Create event lookup for quick access
    event_lookup = {event['vehicle_id']: event for event in events} if events else {}
    
    # Draw detections (bounding boxes)
    for detection in detections:
        bbox = detection.get('bbox', [])
        if len(bbox) == 4:
            x1, y1, x2, y2 = bbox
            # Green box for detections
            cv2.rectangle(output, (x1, y1), (x2, y2), (0, 255, 0), 2)
    
    # Draw tracked objects (IDs and trajectories)
    for object_id, center in tracked_objects.items():
        # Check if this object has an event
        event = event_lookup.get(object_id)
        
        if event:
            # Vehicle with event - use special color
            event_type = event['type']
            if event_type == 'entry':
                color = (0, 255, 255)  # Yellow for entry
                label = f"ID:{object_id} ENTREE"
            else:
                color = (0, 165, 255)  # Orange for exit
                label = f"ID:{object_id} SORTIE"
            circle_radius = 8
        else:
            # Normal tracked vehicle
            color = (255, 0, 0)  # Blue
            label = f"ID:{object_id}"
            circle_radius = 5
        
        # Draw center point
        cv2.circle(output, center, circle_radius, color, -1)
        
        # Draw label with background
        (text_width, text_height), baseline = cv2.getTextSize(
            label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2
        )
        
        cv2.rectangle(
            output,
            (center[0] - 5, center[1] - text_height - 15),
            (center[0] + text_width + 5, center[1] - 5),
            color,
            -1
        )
        
        cv2.putText(
            output, label,
            (center[0], center[1] - 10),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2
        )
        
        # Draw trajectory if available in tracker
        if hasattr(tracker, 'previous_positions') and object_id in tracker.previous_positions:
            points = tracker.previous_positions[object_id] + [center]
            for i in range(1, len(points)):
                cv2.line(output, points[i-1], points[i], color, 2)
    
    # Add info overlay at top
    info_text = f"Vehicles: {len(tracked_objects)} | Frame: {tracker.frame_count if tracker else 0}"
    cv2.rectangle(output, (0, 0), (width, 30), (0, 0, 0), -1)
    cv2.putText(output, info_text, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    
    return output

def get_current_stats(parking_id):
    """Get current parking statistics for a specific parking."""
    with parking_systems_lock:
        if parking_id not in parking_systems:
            return None

        parking = parking_systems[parking_id]
        tracker = parking.get('tracker')
        max_capacity = parking.get('max_capacity', 0)

        if not tracker:
            return None

        tracker_stats = tracker.get_stats()
        current_count = tracker_stats['current_count']

        occupied = current_count
        available = max(0, max_capacity - occupied)
        occupancy_percent = (occupied / max_capacity * 100) if max_capacity > 0 else 0

        return {
            'parking_id': parking_id,
            'max_capacity': max_capacity,
            'occupied': occupied,
            'available': available,
            'occupancy_percent': round(occupancy_percent, 1),
            'total_entries': tracker_stats['total_entries'],
            'total_exits': tracker_stats['total_exits'],
            'timestamp': datetime.now().isoformat()
        }

# --- Main Routes ---
@app.route('/')
def index():
    """Serve the main dashboard page."""
    return render_template('index.html')

@app.route('/debug')
def debug_page():
    """Serve the debug page with video stream."""
    return render_template('debug.html')

# --- API Routes ---
@app.route('/api/parkings', methods=['GET'])
def api_get_parkings():
    """Get a list of all configured parkings."""
    parkings = db.get_parkings()
    return jsonify(parkings)

@app.route('/api/parkings/<int:parking_id>/stats', methods=['GET'])
def api_get_parking_stats(parking_id):
    """Get current statistics for a specific parking."""
    stats = get_current_stats(parking_id)
    if stats:
        return jsonify(stats)
    return jsonify({'error': 'Parking not found or not initialized'}), 404

@app.route('/api/parkings/<int:parking_id>/config', methods=['GET'])
def api_get_parking_config(parking_id):
    # In this new model, max_capacity is the main config.
    # It's already in the parking_systems dict.
    with parking_systems_lock:
        if parking_id in parking_systems:
            return jsonify({
                'max_capacity': parking_systems[parking_id]['max_capacity']
            })
    return jsonify({'error': 'Parking not found'}), 404

@app.route('/api/parkings/<int:parking_id>/config', methods=['POST'])
def api_set_parking_config(parking_id):
    data = request.get_json()
    if 'max_capacity' not in data:
        return jsonify({'error': 'max_capacity is required'}), 400

    max_capacity = int(data['max_capacity'])
    if max_capacity < 1:
        return jsonify({'error': 'max_capacity must be at least 1'}), 400
    
    # Update in the database to persist the change
    db.update_parking_capacity(parking_id, max_capacity)
    
    # Update in the live running system
    with parking_systems_lock:
        if parking_id in parking_systems:
            parking_systems[parking_id]['max_capacity'] = max_capacity
    
    stats = get_current_stats(parking_id)
    if stats:
        socketio.emit('parking_update', stats, namespace='/')

    return jsonify({'success': True, 'max_capacity': max_capacity})


@app.route('/api/parkings/<int:parking_id>/reset', methods=['POST'])
def api_reset_parking_count(parking_id):
    """Reset the vehicle count for a specific parking."""
    with parking_systems_lock:
        if parking_id in parking_systems and parking_systems[parking_id]['tracker']:
            parking_systems[parking_id]['tracker'].reset_count()
            stats = get_current_stats(parking_id)
            if stats:
                socketio.emit('parking_update', stats, namespace='/')
            return jsonify({'success': True, 'message': f'Count for parking {parking_id} reset.'})
    return jsonify({'error': 'Parking not found'}), 404

@app.route('/api/parkings/<int:parking_id>/cameras', methods=['GET'])
def api_get_parking_cameras(parking_id):
    """Get all cameras for a specific parking."""
    cameras = db.get_cameras_for_parking(parking_id)
    return jsonify(cameras)

# --- Video Streaming ---
def generate_video_stream_for_camera(parking_id, camera_id):
    """Generate MJPEG stream from a specific camera's annotated frames."""
    print(f"Starting video stream for Parking {parking_id}, Camera {camera_id}")
    while True:
        try:
            frame = None
            with parking_systems_lock:
                if parking_id in parking_systems and camera_id in parking_systems[parking_id]['cameras']:
                    frame = parking_systems[parking_id]['cameras'][camera_id].get('latest_annotated_frame')

            if frame is not None:
                ret, buffer = cv2.imencode('.jpg', frame)
                if ret:
                    frame_bytes = buffer.tobytes()
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
            else:
                # Placeholder if no frame is available
                placeholder = np.zeros((480, 640, 3), dtype=np.uint8)
                cv2.putText(placeholder, "En attente de video...", (150, 240),
                            cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
                ret, buffer = cv2.imencode('.jpg', placeholder)
                if ret:
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')

            time.sleep(0.033)  # ~30 FPS

        except GeneratorExit:
            print(f"Client disconnected from video stream for camera {camera_id}.")
            break
        except Exception as e:
            print(f"Error in video stream for camera {camera_id}: {e}")
            break


@app.route('/video_feed')
def video_feed():
    """Video streaming route that requires parking and camera IDs."""
    parking_id = request.args.get('parking_id', type=int)
    camera_id = request.args.get('camera_id', type=int)

    if parking_id is None or camera_id is None:
        return "Error: parking_id and camera_id are required.", 400

    return Response(generate_video_stream_for_camera(parking_id, camera_id),
                    mimetype='multipart/x-mixed-replace; boundary=frame')


# --- WebSocket Events ---
@socketio.on('connect')
def handle_connect():
    """Handle a client connection."""
    print(f'Client connected: {request.sid}')

@socketio.on('disconnect')
def handle_disconnect():
    """Handle a client disconnection."""
    print(f'Client disconnected: {request.sid}')

@socketio.on('request_update')
def handle_request_update(data):
    """Handle a manual update request from a client for a specific parking."""
    parking_id = data.get('parking_id')
    if parking_id:
        stats = get_current_stats(parking_id)
        if stats:
            emit('parking_update', stats)

if __name__ == '__main__':
    try:
        initialize_parkings()
        
        server_config = CONFIG.get('server', {})
        host = server_config.get('host', '0.0.0.0')
        port = server_config.get('port', 5000)
        debug = server_config.get('debug', False)
        
        print("\n" + "="*60)
        print("🚗 PARKING MANAGEMENT SYSTEM STARTED")
        print("="*60)
        print(f"Platform: {DETECTED_PLATFORM}")
        print(f"Web interface: http://{host if host != '0.0.0.0' else 'localhost'}:{port}")
        if CONFIG.get('simulation_mode', False):
            print("Mode: SIMULATION (no camera)")
        print("="*60 + "\n")
        
        socketio.run(app, host=host, port=port, debug=debug)
        
    except KeyboardInterrupt:
        print("\nShutting down...")
        running = False
        # Gracefully stop all camera threads
        with parking_systems_lock:
            for parking_id, system in parking_systems.items():
                for cam_id, cam_data in system['cameras'].items():
                    if cam_data['instance']:
                        cam_data['instance'].stop()
    except Exception as e:
        print(f"Error starting application: {e}")
        import traceback
        traceback.print_exc()
