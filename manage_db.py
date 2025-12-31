#!/usr/bin/env python3
"""
Command-line utility for managing the parking database.
Allows adding and viewing parkings and cameras.
"""

import sqlite3
import argparse
import os

DB_PATH = "parking.db"

def get_connection():
    """Establishes a connection to the SQLite database."""
    if not os.path.exists(DB_PATH):
        print(f"Erreur : La base de données '{DB_PATH}' n'a pas été trouvée.")
        print("Veuillez d'abord lancer l'application principale ('app.py') pour la créer.")
        return None

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def add_parking(name, capacity):
    """Adds a new parking to the database."""
    conn = get_connection()
    if not conn:
        return

    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO parkings (name, max_capacity) VALUES (?, ?)",
            (name, int(capacity))
        )
        conn.commit()
        print(f"✅ Parking '{name}' ajouté avec succès avec une capacité de {capacity} places.")
    except sqlite3.IntegrityError:
        print(f"Erreur : Un parking avec le nom '{name}' existe déjà.")
    except Exception as e:
        print(f"Une erreur est survenue : {e}")
    finally:
        conn.close()

def list_parkings():
    """Lists all parkings in the database."""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    cursor.execute("SELECT * FROM parkings ORDER BY id")
    parkings = cursor.fetchall()
    conn.close()

    if not parkings:
        print("Aucun parking trouvé dans la base de données.")
        return

    print("\n--- Liste des Parkings ---")
    print(f"{'ID':<5} | {'Nom':<30} | {'Capacité':<10}")
    print("-" * 50)
    for p in parkings:
        print(f"{p['id']:<5} | {p['name']:<30} | {p['max_capacity']:<10}")
    print("-" * 50)

def add_camera(parking_id, name, source):
    """Adds a new camera to a specific parking."""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()

    # Check if parking exists
    cursor.execute("SELECT id FROM parkings WHERE id = ?", (parking_id,))
    if not cursor.fetchone():
        print(f"Erreur : Aucun parking trouvé avec l'ID {parking_id}.")
        conn.close()
        return

    try:
        cursor.execute(
            "INSERT INTO cameras (parking_id, name, source) VALUES (?, ?, ?)",
            (parking_id, name, source)
        )
        conn.commit()
        print(f"✅ Caméra '{name}' ajoutée avec succès au parking ID {parking_id}.")
        print(f"   Source de la caméra : {source}")
    except Exception as e:
        print(f"Une erreur est survenue : {e}")
    finally:
        conn.close()

def list_cameras(parking_id):
    """Lists all cameras for a specific parking."""
    conn = get_connection()
    if not conn:
        return

    cursor = conn.cursor()
    cursor.execute("SELECT * FROM cameras WHERE parking_id = ? ORDER BY id", (parking_id,))
    cameras = cursor.fetchall()

    cursor.execute("SELECT name FROM parkings WHERE id = ?", (parking_id,))
    parking = cursor.fetchone()
    conn.close()

    if not parking:
        print(f"Erreur : Aucun parking trouvé avec l'ID {parking_id}.")
        return

    print(f"\n--- Caméras pour le Parking '{parking['name']}' (ID: {parking_id}) ---")

    if not cameras:
        print("Aucune caméra trouvée pour ce parking.")
        return

    print(f"{'ID Caméra':<10} | {'Nom':<30} | {'Source'}")
    print("-" * 70)
    for cam in cameras:
        print(f"{cam['id']:<10} | {cam['name']:<30} | {cam['source']}")
    print("-" * 70)


def main():
    """Main function to handle command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Outil de gestion de la base de données du système de parking.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", required=True, help="Commandes disponibles")

    # List Parkings
    parser_list_parkings = subparsers.add_parser("list-parkings", help="Lister tous les parkings.")

    # Add Parking
    parser_add_parking = subparsers.add_parser("add-parking", help="Ajouter un nouveau parking.")
    parser_add_parking.add_argument("name", type=str, help="Nom du parking (ex: 'Parking Principal')")
    parser_add_parking.add_argument("capacity", type=int, help="Capacité maximale du parking (ex: 150)")

    # List Cameras
    parser_list_cameras = subparsers.add_parser("list-cameras", help="Lister les caméras d'un parking spécifique.")
    parser_list_cameras.add_argument("parking_id", type=int, help="ID du parking parent.")

    # Add Camera
    parser_add_camera = subparsers.add_parser("add-camera", help="Ajouter une nouvelle caméra à un parking.")
    parser_add_camera.add_argument("parking_id", type=int, help="ID du parking auquel attacher la caméra.")
    parser_add_camera.add_argument("name", type=str, help="Nom de la caméra (ex: 'Entrée Nord')")
    parser_add_camera.add_argument("source", type=str, help="Source vidéo (ex: 0 pour webcam, '/path/to/video.mp4', ou 'rtsp://user:pass@ip:port/stream')")

    args = parser.parse_args()

    if args.command == "list-parkings":
        list_parkings()
    elif args.command == "add-parking":
        add_parking(args.name, args.capacity)
    elif args.command == "list-cameras":
        list_cameras(args.parking_id)
    elif args.command == "add-camera":
        add_camera(args.parking_id, args.name, args.source)

if __name__ == "__main__":
    main()
