from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from datetime import datetime
from supabase import create_client, Client
import os
from dotenv import load_dotenv
from collections import Counter

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__, static_folder='.', static_url_path='')
CORS(app)

# Initialize AI Model
analyzer = SentimentIntensityAnalyzer()

# Supabase Setup
url: str = os.environ.get("SUPABASE_URL")
key: str = os.environ.get("SUPABASE_KEY")

supabase: Client = None

if url and key:
    try:
        supabase = create_client(url, key)
    except Exception as e:
        print(f"❌ ERROR: Failed to create Supabase client: {e}")
else:
    print("❌ WARNING: Missing SUPABASE_URL or SUPABASE_KEY in .env. Database operations will fail.")

# Serve Frontend
@app.route('/')
def serve_frontend():
    return send_from_directory('.', 'index.html')

# Sentiment Analysis Endpoint
@app.route('/analyze', methods=['POST'])
def analyze_sentiment():
    if not supabase:
        return jsonify({'error': 'Supabase connection not initialized. Check .env file.'}), 500
        
    try:
        data = request.get_json()
        if not data or 'review_text' not in data:
            return jsonify({'error': 'Missing review_text'}), 400
        
        review_text = data['review_text']
        company_name = data.get('company_name', 'Unknown')
        
        # AI Analysis
        sentiment_scores = analyzer.polarity_scores(review_text)
        compound_score = sentiment_scores['compound']
        
        if compound_score >= 0.05:
            sentiment_label = 'positive'
        elif compound_score <= -0.05:
            sentiment_label = 'negative'
        else:
            sentiment_label = 'neutral'
        
        # Score transformation (0 to 10 scale)
        dashboard_score = (compound_score + 1) * 5
        
        # Insert into Supabase
        review_data = {
            "company": company_name,
            "review": review_text,
            "sentiment": sentiment_label,
            "score": dashboard_score
        }
        # The .execute() call can fail if the database is inaccessible or schema is wrong
        _ = supabase.table('reviews').insert(review_data).execute()
        
        return jsonify({
            'sentiment': sentiment_label,
            'score': round(dashboard_score, 2),
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        # Catch any specific database or processing errors here
        print(f"Error during analysis and Supabase insert: {e}")
        return jsonify({'error': f'Server processing failed: {e}'}), 500

# Get All Reviews
@app.route('/reviews', methods=['GET'])
def get_reviews():
    if not supabase:
        return jsonify({'error': 'Supabase connection not initialized.'}), 500

    try:
        # Fetch last 50 reviews from Supabase
        response = supabase.table('reviews').select("*").order('timestamp', desc=True).limit(50).execute()
        return jsonify(response.data)
    except Exception as e:
        print(f"Error fetching reviews from Supabase: {e}")
        return jsonify({'error': f'Failed to fetch reviews: {e}'}), 500

# ---- Helper: safe float coercion ----
def _to_float(val, default=0.0):
    """Coerce Supabase-returned numeric/text to float safely."""
    try:
        # Handles int, float, Decimal, and numeric strings
        return float(val)
    except (TypeError, ValueError):
        return default

# Get Statistics (Helper function to aggregate data in Python)
def calculate_stats():
    # Fetch all data (limit to last 1000 for performance if needed later)
    response = supabase.table('reviews').select("company, sentiment, score").execute()
    data = response.data
    
    if not data:
        # Return sensible defaults if no data is found
        return {'positive': 0, 'negative': 0, 'neutral': 0}, []

    # Sentiment Distribution
    sentiments = [r.get('sentiment', 'neutral') for r in data]
    dist = Counter(sentiments)
    
    # Company Rankings
    company_scores = {}
    company_counts = {}
    for r in data:
        c = r.get('company', 'Unknown')
        # ✅ Coerce score to float regardless of Supabase return type
        score_val = _to_float(r.get('score'), 0.0)
        company_scores[c] = company_scores.get(c, 0.0) + score_val
        company_counts[c] = company_counts.get(c, 0) + 1
        
    rankings = []
    for company in company_scores:
        avg = company_scores[company] / max(company_counts[company], 1)
        rankings.append({'company': company, 'score': round(avg, 1)})
    
    rankings.sort(key=lambda x: x['score'], reverse=True)
    
    return dist, rankings

@app.route('/stats', methods=['GET'])
def get_stats():
    if not supabase:
        return jsonify({'error': 'Supabase connection not initialized.'}), 500

    try:
        dist, rankings = calculate_stats()
        return jsonify({
            'sentiment_distribution': dict(dist), # Convert Counter to dict for JSON
            'company_rankings': rankings
        })
    except Exception as e:
        print(f"Error calculating or fetching stats: {e}")
        return jsonify({'error': f'Failed to fetch stats: {e}'}), 500

@app.route('/predict', methods=['GET'])
def predict_trends():
    # This endpoint is not directly used by the current app.js, but keeping it updated.
    if not supabase:
        return jsonify({'error': 'Supabase connection not initialized.'}), 500
        
    try:
        dist, rankings = calculate_stats()
        total = sum(dist.values())
        positive_rate = (dist.get('positive', 0) / total * 100) if total > 0 else 0
        
        return jsonify({
            'top_company': rankings[0]['company'] if rankings else 'N/A',
            'predicted_positive_growth': round(min(positive_rate * 0.15, 12), 1),
            'risk_level': 'High' if dist.get('negative', 0) > 50 else 'Low',
            'trending': 'Positive' if positive_rate > 60 else 'Mixed'
        })
    except Exception as e:
        print(f"Error in predict_trends: {e}")
        return jsonify({'error': f'Failed to predict trends: {e}'}), 500

if __name__ == '__main__':
    print(f"Server is starting. Supabase URL check: {'OK' if url and key else 'Missing credentials'}")
    app.run(host='127.0.0.1', port=5000, debug=True)
