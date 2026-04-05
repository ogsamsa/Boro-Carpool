# Boro-Carpool
Find a carpool partner in Murfreesboro, TN based on your daily commute!

## Running the Web App

The easiest way to test the matching algorithm is through the included Flask web app.

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Start the server

```bash
python app.py
```

Then open **http://localhost:5000** in your browser.

### 3. Use the form

1. Enter your **User ID** and commute details (origin, destination, departure window).
2. Optionally paste a **route polyline** as a JSON array of `[lat, lon]` pairs, e.g.
   `[[35.8456,-86.3903],[36.1627,-86.7816]]`
3. Click **Find Matches** to see the top carpool candidates ranked by a combined score.
4. Click **Reset Sample Data** to restore the four built-in sample commutes at any time.

The app pre-loads four sample commutes in the Murfreesboro / Nashville area so you can
start testing immediately without adding your own data first.

### API endpoints

| Method | Path        | Description                                      |
|--------|-------------|--------------------------------------------------|
| GET    | `/`         | Serve the HTML form                              |
| POST   | `/match`    | Submit a commute and receive ranked match results |
| GET    | `/commutes` | List all commutes currently in the pool (JSON)   |
| POST   | `/reset`    | Reset the pool to the original sample data       |

### Example: calling the API directly

```bash
curl -s -X POST http://localhost:5000/match \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "testuser",
    "origin_lat": 35.8456, "origin_lon": -86.3903,
    "dest_lat": 36.1627,   "dest_lon": -86.7816,
    "time_start": "07:00", "time_end": "09:00"
  }' | python -m json.tool
```

## Running the Tests

```bash
python -m pytest tests/ -v
```
