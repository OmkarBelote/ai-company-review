from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from datetime import datetime
import os
from dotenv import load_dotenv
from collections import Counter
import httpx

# Load env
load_dotenv()

app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

# Sentiment analyzer
analyzer = SentimentIntensityAnalyzer()

# Supabase REST config
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")

if not SUPABASE_URL or not SUPABASE_KEY:
    print("❌ WARNING: Missing SUPABASE_URL or SUPABASE_KEY in environment.")

REST_BASE = f"{SUPABASE_URL}/rest/v1"
TABLE = "reviews"

# httpx client that IGNORES any environment proxies (proxy-safe on Render)
def http_client():
    return httpx.Client(timeout=20.0, trust_env=False)

def sb_headers():
    return {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

# ---------- Static frontend ----------
@app.route("/")
def serve_frontend():
    return send_from_directory(".", "index.html")

# ---------- API: analyze & insert ----------
@app.route("/analyze", methods=["POST"])
def analyze_sentiment():
    if not SUPABASE_URL or not SUPABASE_KEY:
        return jsonify({"error": "Supabase not configured on server."}), 500

    try:
        data = request.get_json(force=True)
        if not data or "review_text" not in data:
            return jsonify({"error": "Missing review_text"}), 400

        review_text = data["review_text"]
        company_name = data.get("company_name", "Unknown")

        # VADER analysis
        scores = analyzer.polarity_scores(review_text)
        compound = scores["compound"]
        if compound >= 0.05:
            sentiment = "positive"
        elif compound <= -0.05:
            sentiment = "negative"
        else:
            sentiment = "neutral"

        dashboard_score = (compound + 1) * 5  # 0..10

        # Insert row via Supabase REST
        row = {
            "company": company_name,
            "review": review_text,
            "sentiment": sentiment,
            "score": dashboard_score,
            # If your table has a trigger/default for timestamp you can omit it
            "timestamp": datetime.utcnow().isoformat(),
        }

        with http_client() as client:
            r = client.post(
                f"{REST_BASE}/{TABLE}",
                headers={**sb_headers(), "Prefer": "return=representation"},
                json=row,
            )
        if r.status_code >= 300:
            return jsonify({"error": f"Supabase insert failed: {r.text}"}), 500

        return jsonify({
            "sentiment": sentiment,
            "score": round(dashboard_score, 2),
            "timestamp": datetime.utcnow().isoformat(),
        })

    except Exception as e:
        print(f"Error in /analyze: {e}")
        return jsonify({"error": f"Server processing failed: {e}"}), 500

# ---------- API: recent reviews ----------
@app.route("/reviews", methods=["GET"])
def get_reviews():
    if not SUPABASE_URL or not SUPABASE_KEY:
        return jsonify({"error": "Supabase not configured on server."}), 500
    try:
        params = {
            "select": "*",
            "order": "timestamp.desc",
            "limit": "50",
        }
        with http_client() as client:
            r = client.get(f"{REST_BASE}/{TABLE}", headers=sb_headers(), params=params)
        if r.status_code >= 300:
            return jsonify({"error": f"Fetch failed: {r.text}"}), 500
        return jsonify(r.json())
    except Exception as e:
        print(f"Error in /reviews: {e}")
        return jsonify({"error": f"Failed to fetch reviews: {e}"}), 500

# ---------- Helpers ----------
def _to_float(val, default=0.0):
    try:
        return float(val)
    except (TypeError, ValueError):
        return default

def _fetch_for_stats():
    params = {"select": "company,sentiment,score"}
    with http_client() as client:
        r = client.get(f"{REST_BASE}/{TABLE}", headers=sb_headers(), params=params)
    if r.status_code >= 300:
        raise RuntimeError(r.text)
    return r.json()

def calculate_stats():
    data = _fetch_for_stats()
    if not data:
        return {"positive": 0, "negative": 0, "neutral": 0}, []

    # Distribution
    sentiments = [row.get("sentiment", "neutral") for row in data]
    dist = Counter(sentiments)

    # Company rankings (average score)
    company_scores = {}
    company_counts = {}
    for row in data:
        c = row.get("company", "Unknown")
        s = _to_float(row.get("score"), 0.0)
        company_scores[c] = company_scores.get(c, 0.0) + s
        company_counts[c] = company_counts.get(c, 0) + 1

    rankings = []
    for c in company_scores:
        avg = company_scores[c] / max(company_counts[c], 1)
        rankings.append({"company": c, "score": round(avg, 1)})
    rankings.sort(key=lambda x: x["score"], reverse=True)
    return dist, rankings

# ---------- API: stats ----------
@app.route("/stats", methods=["GET"])
def get_stats():
    if not SUPABASE_URL or not SUPABASE_KEY:
        return jsonify({"error": "Supabase connection not initialized."}), 500
    try:
        dist, rankings = calculate_stats()
        return jsonify({
            "sentiment_distribution": dict(dist),
            "company_rankings": rankings,
        })
    except Exception as e:
        print(f"Error in /stats: {e}")
        return jsonify({"error": f"Failed to fetch stats: {e}"}), 500

# ---------- API: predict (kept for parity) ----------
@app.route("/predict", methods=["GET"])
def predict_trends():
    if not SUPABASE_URL or not SUPABASE_KEY:
        return jsonify({"error": "Supabase connection not initialized."}), 500
    try:
        dist, rankings = calculate_stats()
        total = sum(dist.values())
        positive_rate = (dist.get("positive", 0) / total * 100) if total > 0 else 0
        return jsonify({
            "top_company": rankings[0]["company"] if rankings else "N/A",
            "predicted_positive_growth": round(min(positive_rate * 0.15, 12), 1),
            "risk_level": "High" if dist.get("negative", 0) > 50 else "Low",
            "trending": "Positive" if positive_rate > 60 else "Mixed",
        })
    except Exception as e:
        print(f"Error in /predict: {e}")
        return jsonify({"error": f"Failed to predict trends: {e}"}), 500

if __name__ == "__main__":
    print(f"Server starting. Supabase URL set: {bool(SUPABASE_URL)}")
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
