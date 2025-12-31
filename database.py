"""
Database module for parking management system.
Handles SQLite database operations for multi-parking configuration and event logging.
"""
import sqlite3
from typing import Dict, List, Optional
import threading

class Database:
    def __init__(self, db_path: str = "parking.db"):
        """Initialize database connection and create tables if needed."""
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_db()

    def _get_connection(self):
        """Get a new database connection."""
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Create database tables if they don't exist."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()

            # Parkings table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS parkings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    max_capacity INTEGER NOT NULL
                )
            ''')

            # Cameras table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS cameras (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    parking_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    source TEXT NOT NULL,
                    FOREIGN KEY (parking_id) REFERENCES parkings (id)
                )
            ''')

            # Events table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    vehicle_id INTEGER,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    current_count INTEGER,
                    parking_id INTEGER,
                    FOREIGN KEY (parking_id) REFERENCES parkings (id)
                )
            ''')

            # Migration for adding parking_id to events table
            try:
                cursor.execute("SELECT parking_id FROM events LIMIT 1")
            except sqlite3.OperationalError:
                print("Migrating events table: adding parking_id column...")
                cursor.execute("ALTER TABLE events ADD COLUMN parking_id INTEGER")

            conn.commit()
            conn.close()

    def get_parkings(self) -> List[Dict]:
        """Get all parkings."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM parkings ORDER BY id")
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]

    def add_parking(self, name: str, max_capacity: int) -> Optional[int]:
        """Adds a new parking and returns its ID."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            try:
                cursor.execute(
                    "INSERT INTO parkings (name, max_capacity) VALUES (?, ?)",
                    (name, max_capacity)
                )
                conn.commit()
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                return None  # Name already exists
            finally:
                conn.close()

    def get_cameras_for_parking(self, parking_id: int) -> List[Dict]:
        """Get all cameras for a specific parking."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM cameras WHERE parking_id = ? ORDER BY id", (parking_id,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]

    def add_camera(self, parking_id: int, name: str, source: str) -> int:
        """Adds a new camera to a parking and returns its ID."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO cameras (parking_id, name, source) VALUES (?, ?, ?)",
                (parking_id, name, source)
            )
            conn.commit()
            return cursor.lastrowid

    def update_parking_capacity(self, parking_id: int, new_capacity: int):
        """Update the max_capacity for a specific parking."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE parkings SET max_capacity = ? WHERE id = ?",
                (new_capacity, parking_id)
            )
            conn.commit()
            conn.close()

    def log_event(self, event_type: str, vehicle_id: int, current_count: int, parking_id: int):
        """Log an entry or exit event."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                '''INSERT INTO events (event_type, vehicle_id, current_count, parking_id)
                   VALUES (?, ?, ?, ?)''',
                (event_type, vehicle_id, current_count, parking_id)
            )
            conn.commit()
            conn.close()

    def get_recent_events(self, limit: int = 100) -> List[Dict]:
        """Get recent events."""
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            cursor.execute(
                'SELECT * FROM events ORDER BY timestamp DESC, id DESC LIMIT ?',
                (limit,)
            )
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
