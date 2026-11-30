#!/usr/bin/env python3
from __future__ import annotations

import os
import sqlite3

from flask import Flask, jsonify, request, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.environ.get("DIST") or os.path.join(HERE, "dist")
DB_PATH = os.environ.get("DB_PATH") or os.path.join(HERE, "app.db")
with open(os.path.join(HERE, "flag.txt")) as f:
    FLAG = f.read().strip()

app = Flask(__name__, static_folder=None)


def init_db() -> None:
    con = sqlite3.connect(DB_PATH)
    con.executescript(
        """
        DROP TABLE IF EXISTS messages;
        DROP TABLE IF EXISTS secret;
        CREATE TABLE messages (id INTEGER PRIMARY KEY, room TEXT, author TEXT, text TEXT);
        CREATE TABLE secret (id INTEGER PRIMARY KEY, name TEXT, value TEXT);
        """
    )
    messages = [
        ("emergency", "Red", "I was in electrical doing wires"),
        ("emergency", "Blue", "red is kinda sus ngl"),
        ("emergency", "Green", "where? I was in medbay with cyan"),
        ("emergency", "Cyan", "can confirm, green was with me the whole round"),
        ("emergency", "Pink", "why is red so quiet all of a sudden"),
        ("emergency", "Red", "I'm not the impostor, I swear on the skeld"),
        ("cafeteria", "Lime", "emergency meeting, someone just vented in front of me"),
        ("cafeteria", "Orange", "I saw purple fake the download task"),
        ("reactor", "White", "reactor meltdown, someone come fix it"),
        ("reactor", "Black", "on my way, hold the sabotage"),
    ]
    con.executemany(
        "INSERT INTO messages (room, author, text) VALUES (?, ?, ?)", messages
    )
    con.execute("INSERT INTO secret (name, value) VALUES (?, ?)", ("flag", FLAG))
    con.execute(
        "INSERT INTO secret (name, value) VALUES (?, ?)",
        ("note", "admin memo: rotate the vent access code after the next round"),
    )
    con.commit()
    con.close()


@app.route("/api/messages")
def api_messages():
    room = request.args.get("room", "emergency")
    query = "SELECT author, text FROM messages WHERE room = '%s'" % room
    con = sqlite3.connect(DB_PATH)
    try:
        rows = con.execute(query).fetchall()
    except sqlite3.Error:
        return jsonify({"error": "database error"}), 500
    finally:
        con.close()
    return jsonify([{"author": author, "text": text} for author, text in rows])


@app.route("/")
def index():
    return send_from_directory(DIST, "index.html")


@app.route("/<path:path>")
def static_files(path):
    return send_from_directory(DIST, path)


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
