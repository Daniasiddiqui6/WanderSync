import sqlite3
import os

DB_PATH = r"C:\Users\ABC\Desktop\wander sync\backend\data\chat_sessions.db"

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# Add new column
try:
    cur.execute("ALTER TABLE sessions ADD COLUMN last_place TEXT;")
    print("✅ Column last_place added successfully!")
except Exception as e:
    print("⚠️ Error:", e)

conn.commit()
conn.close()
