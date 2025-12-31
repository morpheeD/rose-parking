"""
Test script for database operations with the new multi-parking schema.
"""

from database import Database
import os
import pytest

@pytest.fixture
def db():
    """Pytest fixture to set up and tear down a test database."""
    test_db_path = "test_parking.db"
    # Ensure the test db doesn't exist before starting
    if os.path.exists(test_db_path):
        os.remove(test_db_path)

    # Initialize the database for the test
    database = Database(db_path=test_db_path)

    # Yield the database object to the test function
    yield database
    
    # Teardown: remove the test database after the test is done
    if os.path.exists(test_db_path):
        os.remove(test_db_path)

def test_add_and_list_parkings(db):
    """Test adding and listing parkings."""
    print("Testing: Add and List Parkings")

    # Initially, should be no parkings
    assert db.get_parkings() == []

    # Add a first parking
    parking_id_1 = db.add_parking("Parking Principal", 100)
    assert parking_id_1 is not None

    # Add a second parking
    parking_id_2 = db.add_parking("Parking Visiteurs", 50)
    assert parking_id_2 is not None

    # Verify they are listed correctly
    parkings = db.get_parkings()
    assert len(parkings) == 2
    assert parkings[0]['name'] == "Parking Principal"
    assert parkings[0]['max_capacity'] == 100
    assert parkings[1]['name'] == "Parking Visiteurs"
    assert parkings[1]['max_capacity'] == 50
    print("✓ Parkings added and listed successfully.")

def test_add_and_list_cameras(db):
    """Test adding and listing cameras for a parking."""
    print("\nTesting: Add and List Cameras")

    # Add a parking to associate cameras with
    parking_id = db.add_parking("Parking Sud", 75)
    assert parking_id is not None

    # Initially, should be no cameras for this parking
    assert db.get_cameras_for_parking(parking_id) == []

    # Add cameras
    cam_id_1 = db.add_camera(parking_id, "Entrée A", "rtsp://cam1")
    cam_id_2 = db.add_camera(parking_id, "Sortie B", "0")

    # Verify cameras are listed correctly
    cameras = db.get_cameras_for_parking(parking_id)
    assert len(cameras) == 2
    assert cameras[0]['name'] == "Entrée A"
    assert cameras[0]['source'] == "rtsp://cam1"
    assert cameras[1]['name'] == "Sortie B"
    assert cameras[1]['source'] == "0"
    print("✓ Cameras added and listed successfully.")

def test_log_and_retrieve_events(db):
    """Test logging and retrieving events with parking_id."""
    print("\nTesting: Log and Retrieve Events")

    # Add two parkings
    p1_id = db.add_parking("P1", 10)
    p2_id = db.add_parking("P2", 20)

    # Log events for both parkings
    db.log_event('entry', vehicle_id=1, current_count=1, parking_id=p1_id)
    db.log_event('entry', vehicle_id=2, current_count=1, parking_id=p2_id)
    db.log_event('exit', vehicle_id=1, current_count=0, parking_id=p1_id)

    # Retrieve all recent events
    events = db.get_recent_events(limit=10)
    assert len(events) == 3

    # Check if parking_id is correctly associated
    event_p1_exit = events[0] # Most recent is the exit
    event_p2_entry = events[1]
    event_p1_entry = events[2]

    assert event_p1_exit['parking_id'] == p1_id
    assert event_p1_exit['event_type'] == 'exit'

    assert event_p2_entry['parking_id'] == p2_id

    assert event_p1_entry['parking_id'] == p1_id
    assert event_p1_entry['event_type'] == 'entry'
    print("✓ Events logged and retrieved successfully with correct parking_id.")

def test_update_parking_capacity(db):
    """Test updating the capacity of a parking."""
    print("\nTesting: Update Parking Capacity")

    parking_id = db.add_parking("Parking Modifiable", 99)

    # Update capacity
    db.update_parking_capacity(parking_id, 120)

    # Verify the change
    parkings = db.get_parkings()
    updated_parking = next((p for p in parkings if p['id'] == parking_id), None)

    assert updated_parking is not None
    assert updated_parking['max_capacity'] == 120
    print("✓ Parking capacity updated successfully.")
