import os, json, time, sqlite3, requests, random
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, g, redirect, url_for, session
from flask_cors import CORS
from dotenv import load_dotenv

# ==== ENV KEYS ====
load_dotenv()
OPENAI_API_KEY        = os.getenv("OPENAI_API_KEY")
GOOGLE_PLACES_KEY     = os.getenv("GOOGLE_PLACES_KEY")
OPENWEATHER_KEY       = os.getenv("OPENWEATHER_API_KEY")
EXCHANGERATE_KEY      = os.getenv("EXCHANGERATE_API_KEY")
AMADEUS_CLIENT_ID     = os.getenv("AMADEUS_CLIENT_ID")
AMADEUS_CLIENT_SECRET = os.getenv("AMADEUS_CLIENT_SECRET")
ORS_API_KEY           = os.getenv("ORS_API_KEY")

DB_PATH = os.path.join(os.path.dirname(__file__), "wandersync.db")
app = Flask(__name__, template_folder="templates", static_folder="static")
CORS(app, resources={r"/*": {"origins": ["http://localhost:3000", "http://127.0.0.1:3000"]}})
app.config['SECRET_KEY'] = os.getenv("SECRET_KEY", "dev-secret")

# ================= Helpers: HTTP with retry/backoff =================
def _backoff_sleep(attempt: int):
    # exponential backoff with jitter: 0.5, 1, 2, 4 sec ± jitter
    base = min(4, 0.5 * (2 ** attempt))
    time.sleep(base + random.uniform(0, 0.25))

def safe_get(url, *, headers=None, params=None, timeout=25, max_retries=3, expect_json=True):
    last_err = None
    for attempt in range(max_retries):
        try:
            r = requests.get(url, headers=headers, params=params, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                _backoff_sleep(attempt)
                continue
            r.raise_for_status()
            return r.json() if expect_json else r
        except requests.exceptions.RequestException as e:
            last_err = e
            _backoff_sleep(attempt)
    raise last_err or Exception("Request failed")

def safe_post(url, *, headers=None, data=None, json_body=None, timeout=30, max_retries=3):
    last_err = None
    for attempt in range(max_retries):
        try:
            r = requests.post(url, headers=headers, data=data, json=json_body, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 504):
                _backoff_sleep(attempt)
                continue
            r.raise_for_status()
            return r.json()
        except requests.exceptions.RequestException as e:
            last_err = e
            _backoff_sleep(attempt)
    raise last_err or Exception("Request failed")

def get_db():
    db = getattr(g, "_database", None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db

def init_db():
    db = get_db()
    db.execute("""CREATE TABLE IF NOT EXISTS conversations(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role TEXT, message TEXT, created_at REAL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT, password TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS trip_sessions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT,
        current_step TEXT,
        trip_data TEXT,
        created_at REAL
    )""")
    db.commit()
@app.teardown_appcontext
def close_connection(e):
    db = getattr(g, "_database", None)
    if db: db.close()

# ============= AUTH ROUTES =============
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","").strip()
        if not username or not password:
            return "Username/Password required", 400
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password))
        conn.commit()
        conn.close()
        return redirect(url_for("login"))
    return render_template("signup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","").strip()
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT * FROM users WHERE username = ? AND password = ?", (username, password))
        user = c.fetchone()
        conn.close()
        if user:
            session["username"] = user[1]
            return redirect(url_for("chatbot"))
        else:
            return "Invalid credentials. Please try again."
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.pop("username", None)
    return redirect(url_for("chatbot"))

# ================= Amadeus helpers (token cache) =================
_AMADEUS_TOKEN = {"token": None, "expires_at": datetime.utcnow()}

def amadeus_token():
    global _AMADEUS_TOKEN
    # simple cache: assume 60 minutes lifetime
    if _AMADEUS_TOKEN["token"] and datetime.utcnow() < _AMADEUS_TOKEN["expires_at"]:
        return _AMADEUS_TOKEN["token"]
    data = {"grant_type": "client_credentials",
            "client_id": AMADEUS_CLIENT_ID, "client_secret": AMADEUS_CLIENT_SECRET}
    js = safe_post("https://test.api.amadeus.com/v1/security/oauth2/token", data=data, max_retries=3)
    tok = js.get("access_token")
    if not tok:
        raise Exception("Failed to obtain Amadeus token")
    _AMADEUS_TOKEN["token"] = tok
    _AMADEUS_TOKEN["expires_at"] = datetime.utcnow() + timedelta(minutes=60)
    return tok

def amadeus_get(path, params=None):
    token = amadeus_token()
    url = f"https://test.api.amadeus.com{path}"
    headers = {"Authorization": f"Bearer {token}"}
    try:
        return safe_get(url, headers=headers, params=params, timeout=30, max_retries=3)
    except requests.HTTPError as e:
        # retry once with fresh token on 401
        if getattr(e.response, "status_code", None) == 401:
            token = amadeus_token()
            headers = {"Authorization": f"Bearer {token}"}
            return safe_get(url, headers=headers, params=params, timeout=30, max_retries=3)
        raise

def amadeus_city_iata(keyword: str):
    if not keyword:
        return None
    try:
        data = amadeus_get("/v1/reference-data/locations", {
            "keyword": keyword, "subType": "CITY"
        })
        for it in data.get("data", []):
            if it.get("iataCode"):
                return it["iataCode"]
    except Exception:
        pass
    return None

def ors_geo(query: str):
    url = "https://api.openrouteservice.org/geocode/search"
    params = {"api_key": ORS_API_KEY, "text": query}
    js = safe_get(url, params=params)
    feats = js.get("features", [])
    if feats:
        c = feats[0]
        coords = c["geometry"]["coordinates"]  # [lng, lat]
        return {
            "lat": coords[1],
            "lng": coords[0],
            "name": c["properties"].get("name"),
            "address": c["properties"].get("label")
        }
    return None

TRIP_STEPS = [
    "planning",
    "searching",
    "booking",
    "luggage",
    "visa",
    "money",
    "flight",
    "enjoy"
]

def get_current_trip(username):
    db = get_db()
    row = db.execute(
        "SELECT * FROM trip_sessions WHERE username=? ORDER BY id DESC LIMIT 1",
        (username,)
    ).fetchone()
    return row
# ============= TEMPLATE ROUTES =============
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/chatbot")
def chatbot():
    username = session.get("username", None)
    return render_template("chatbot.html", username=username)

@app.route("/smartai")
def smartai():
    return render_template("smartai.html")

# ============= Clerk ROUTES =============
@app.route("/profile", methods=["GET"])
def profile():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return jsonify({"error": "No token"}), 401
    if not _CLERK_AVAILABLE:
        return jsonify({"error": "Clerk SDK not configured on server"}), 501
    token = auth_header.split(" ")[1]
    try:
        session_obj = clerk.sessions.verify(token)
        user = clerk.users.retrieve(session_obj.user_id)
        return jsonify({
            "id": user.id,
            "email": user.email_addresses[0].email_address if user.email_addresses else None,
            "first_name": user.first_name,
            "last_name": user.last_name
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 401

# ============= OpenAI helper =============
def call_openai_with_backoff(messages):
    if not OPENAI_API_KEY:
        raise Exception("OPENAI_API_KEY missing")
    headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type":"application/json"}
    body = {
        "model": "gpt-4o-mini",
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 900
    }
    last_err = None
    for attempt in range(4):
        try:
            r = requests.post("https://api.openai.com/v1/chat/completions",
                              headers=headers, json=body, timeout=60)
            if r.status_code in (429, 500, 502, 503, 504):
                _backoff_sleep(attempt)
                continue
            r.raise_for_status()
            js = r.json()
            return js["choices"][0]["message"]["content"]
        except requests.exceptions.RequestException as e:
            last_err = e
            _backoff_sleep(attempt)
    raise last_err or Exception("OpenAI request failed")

# ============= API ROUTES =============
@app.route("/api/init", methods=["POST"])
def api_init():
    init_db()
    return jsonify({"ok": True})

@app.route("/api/chat", methods=["POST"])
def api_chat():
    try:
        username = session.get("username", "guest")
        msg = (request.json or {}).get("message", "").strip()
        if not msg:
            return jsonify({"error": "No message provided"}), 400

        db = get_db()
        sess = get_current_trip(username)

        if not sess:
            # start new trip
            db.execute(
                "INSERT INTO trip_sessions(username, current_step, trip_data, created_at) VALUES (?,?,?,?)",
                (username, "planning", json.dumps({}), time.time())
            )
            db.commit()
            return jsonify({"reply": "Let's start planning your trip! Where would you like to go?", "step": "planning"})

        current_step = sess["current_step"]
        trip_data = json.loads(sess["trip_data"] or "{}")

        reply, next_step = "", current_step

        # === STEP HANDLERS ===
        if current_step == "planning":
            if msg.lower() in ["yes", "haan", "ok", "ji"]:
                reply = "Great! Where would you like to go? Please provide a destination city or country."
                next_step = "planning"
            else:
                # Try to process the destination
                geo = ors_geo(msg)
                if geo:
                    trip_data["destination"] = msg
                    trip_data["geo"] = geo
                    next_step = "searching"
                    reply = f"Destination set: {msg}. Now searching flights and hotels..."
                else:
                    reply = f"Sorry, I couldn’t find a valid destination for '{msg}'. Please provide a valid city or country."
            
        elif current_step == "searching":
            dest_code = amadeus_city_iata(trip_data.get("destination"))

            if not dest_code:
                reply = f"Sorry, I couldn’t find a valid IATA airport code for {trip_data.get('destination')}."
                return jsonify({"reply": reply, "step": current_step, "trip_data": trip_data})

            try:
                flights = amadeus_get("/v2/shopping/flight-offers", {
                    "originLocationCode": "ISB",  # you can later replace this with dynamic origin
                    "destinationLocationCode": dest_code,
                    "departureDate": (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d"),
                    "adults": 1
                })
                trip_data["flights"] = flights
                next_step = "booking"
                reply = "Here are some flight options. Would you like me to also suggest hotels?"
            except Exception as e:
                reply = f"Could not fetch flights: {str(e)}"

        elif current_step == "booking":
            trip_data["booking_link"] = f"https://www.booking.com/searchresults.html?ss={trip_data['destination']}"
            next_step = "luggage"
            reply = "I found hotels for you. Let's check your packing list! Please share your travel dates."

        elif current_step == "luggage":
            geo = trip_data.get("geo")
            if geo:
                url = f"https://api.openweathermap.org/data/2.5/weather?lat={geo['lat']}&lon={geo['lng']}&units=metric&appid={OPENWEATHER_KEY}"
                w = safe_get(url)
                t = round(w["main"]["temp"])
                if t >= 25:
                    items = ["Light clothes", "Sunglasses", "Hat", "Sunscreen"]
                elif t >= 15:
                    items = ["Light jacket", "Jeans", "Sneakers"]
                else:
                    items = ["Warm jacket", "Thermals", "Gloves", "Scarf"]
                trip_data["packing"] = items
            next_step = "visa"
            reply = "Packing list ready. Now checking visa requirements..."

        elif current_step == "visa":
            trip_data["visa"] = {"requirement": "Visa rules vary by nationality. Please confirm passport."}
            next_step = "money"
            reply = "Visa info loaded. Let's look at money exchange rates."

        elif current_step == "money":
            url = f"https://v6.exchangerate-api.com/v6/{EXCHANGERATE_KEY}/latest/USD"
            rates = safe_get(url)
            trip_data["fx"] = rates.get("conversion_rates", {}).get("PKR")
            next_step = "flight"
            reply = f"Exchange rate added. Now confirming your flight booking options."

        elif current_step == "flight":
            next_step = "enjoy"
            reply = "Flights confirmed 🎉 Enjoy your trip!"

        else:
            reply = "Your trip is complete. Have a safe journey!"
            next_step = "enjoy"

        # update session
        db.execute("UPDATE trip_sessions SET current_step=?, trip_data=? WHERE id=?",
                   (next_step, json.dumps(trip_data), sess["id"]))
        db.commit()

        return jsonify({"reply": reply, "step": next_step, "trip_data": trip_data})

    except Exception as e:
        return jsonify({"error": f"Internal error: {str(e)}"}), 500
@app.route("/api/weather")
def api_weather():
    lat = request.args.get("lat"); lon = request.args.get("lon")
    if not (lat and lon):
        return jsonify({"error":"lat,lon required"}), 400
    if not OPENWEATHER_KEY:
        return jsonify({"error":"OPENWEATHER_API_KEY missing"}), 500
    try:
        url = f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}&units=metric&appid={OPENWEATHER_KEY}"
        js = safe_get(url)
        return jsonify(js)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/taxi")
def api_taxi():
    origin = request.args.get("origin")  # "lat,lng"
    if not origin:
        return jsonify({"error": "Origin required"}), 400
    try:
        lat, lng = map(float, origin.split(","))
        # Destination: Karachi airport
        dest_lat, dest_lng = 24.9065, 67.1608
        url = "https://api.openrouteservice.org/v2/matrix/driving-car"
        headers = {"Authorization": ORS_API_KEY, "Content-Type": "application/json"}
        body = {"locations": [[lng, lat], [dest_lng, dest_lat]]}
        r = requests.post(url, headers=headers, json=body, timeout=20)
        r.raise_for_status()
        js = r.json()
        dist = js["distances"][0][1] / 1000
        dur = js["durations"][0][1] / 60
        return jsonify({
            "distance": f"{dist:.1f} km",
            "duration": f"{int(dur)} min"
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/booking_link")
def api_booking_link():
    place = request.args.get("place","").strip()
    if not place: return jsonify({"error":"place required"}), 400
    q = requests.utils.quote(place)
    return jsonify({"booking_link": f"https://www.booking.com/searchresults.html?ss={q}"})

@app.route("/api/iata")
def api_iata():
    q = request.args.get("q","")
    code = amadeus_city_iata(q) if q else None
    return jsonify({"iata": code})

@app.route("/api/luggage")
def api_luggage():
    lat = request.args.get("lat"); lon = request.args.get("lon")
    if not (lat and lon):
        return jsonify({"error":"lat,lon required"}),400
    if not OPENWEATHER_KEY:
        return jsonify({"error":"OPENWEATHER_API_KEY missing"}), 500
    try:
        url = f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}&units=metric&appid={OPENWEATHER_KEY}"
        w = safe_get(url, timeout=20)
        t = round(w["main"]["temp"])
        if t>=25: items=["Light clothes","Sunglasses","Hat","Sunscreen"]
        elif t>=15: items=["Light jacket","Jeans","Sneakers"]
        else: items=["Warm jacket","Thermals","Gloves","Scarf"]
        return jsonify({"temp":t,"weather":w["weather"][0]["description"],"packing":items})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/visa")
def api_visa():
    passport = request.args.get("passport","").upper()
    dest = request.args.get("destination","").upper()
    try:
        path = os.path.join(os.path.dirname(__file__), "data", "visa.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        key = f"{passport}-{dest}"
        req = data.get(key, "Visa rules vary. Check embassy.")
        return jsonify({"passport":passport,"destination":dest,"requirement":req})
    except FileNotFoundError:
        return jsonify({"error":"visa.json not found"}), 500
    except Exception as e:
        return jsonify({"error":str(e)}), 500

# ============= MAIN =============
if __name__=="__main__":
    if not os.path.exists(DB_PATH): open(DB_PATH,"a").close()
    with app.app_context(): init_db()
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=True, threaded=True)
