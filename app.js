document.addEventListener('DOMContentLoaded', () => {
    
    // Initialize Tilt Effect
    VanillaTilt.init(document.querySelectorAll("[data-tilt]"), {
        max: 5,
        speed: 400,
        glare: true,
        "max-glare": 0.2
    });

    // Data Store
    const dataStore = {
        companyScores: {}, 
        totalPositive: 0,
        totalNegative: 0,
        totalNeutral: 0,
        recentReviews: []
    };

    // Common company names for autocomplete
    const companies = ['Google', 'Microsoft', 'Amazon', 'Apple', 'Meta', 'Netflix', 'Tesla', 'IBM', 'Oracle', 'SAP', 'Salesforce', 'Adobe', 'Intel', 'Nvidia', 'TCS', 'Infosys', 'Wipro', 'Cognizant', 'Accenture', 'Deloitte'];

    // Elements
    const form = document.getElementById('review-form');
    const companyInput = document.getElementById('company-name');
    const reviewInput = document.getElementById('review-text');
    const submitBtn = form.querySelector('.btn-submit');
    const btnText = submitBtn.querySelector('.btn-text');
    const btnLoader = submitBtn.querySelector('.loader');
    const reviewsFeed = document.getElementById('recent-reviews-feed');
    const charCount = document.getElementById('char-count');
    const suggestions = document.getElementById('company-suggestions');

    // Character Counter
    reviewInput.addEventListener('input', () => {
        const count = reviewInput.value.length;
        charCount.textContent = count;
        charCount.style.color = count > 500 ? 'var(--danger)' : 'var(--text-secondary)';
    });

    // Autocomplete
    companyInput.addEventListener('input', () => {
        const value = companyInput.value.toLowerCase();
        if (value.length < 1) {
            suggestions.classList.remove('active');
            return;
        }
        
        const matches = companies.filter(c => c.toLowerCase().includes(value));
        if (matches.length > 0) {
            suggestions.innerHTML = matches.map(c => 
                `<div class="suggestion-item" data-company="${c}">${c}</div>`
            ).join('');
            suggestions.classList.add('active');
        } else {
            suggestions.classList.remove('active');
        }
    });

    suggestions.addEventListener('click', (e) => {
        if (e.target.classList.contains('suggestion-item')) {
            companyInput.value = e.target.dataset.company;
            suggestions.classList.remove('active');
        }
    });

    // Form Submission
    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        
        const company = companyInput.value.trim();
        const review = reviewInput.value.trim();
        
        if (!company || !review) {
            showNotification('Please fill in both fields.', 'error');
            return;
        }
        
        toggleLoading(true);
        
        try {
            await analyzeReview(company, review);
            await loadInitialData();
            form.reset();
            charCount.textContent = '0';
            showNotification('Review analyzed and saved successfully!', 'success');
        } catch (error) {
            console.error('Error during analysis or data load:', error);
            showNotification('Failed to analyze review or refresh dashboard. Check server connection.', 'error');
        } finally {
            toggleLoading(false);
        }
    });

    // API Call: Submit Review
    async function analyzeReview(company, review) {
        const response = await fetch('/analyze', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ company_name: company, review_text: review })
        });
        
        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(`API Error: ${response.status} - ${errorData.error || response.statusText}`);
        }
        return await response.json();
    }

    // Update Dashboard UI
    function updateDashboard() {
        document.getElementById('total-positive').textContent = dataStore.totalPositive;
        document.getElementById('total-negative').textContent = dataStore.totalNegative;
        document.getElementById('total-neutral').textContent = dataStore.totalNeutral;
        
        updateCharts();
        updateReviewsFeed();
    }

    // Initialize/Update Charts
    function updateCharts() {
        // Use Chart.getChart for robust retrieval and destruction of existing charts
        const barCanvas = document.getElementById('company-sentiment-chart');
        const doughnutCanvas = document.getElementById('sentiment-distribution-chart');
        
        let existingBarChart = Chart.getChart(barCanvas);
        if (existingBarChart) existingBarChart.destroy();

        let existingDoughnutChart = Chart.getChart(doughnutCanvas);
        if (existingDoughnutChart) existingDoughnutChart.destroy();
        
        // Prepare Data
        const sorted = Object.entries(dataStore.companyScores).sort(([,a], [,b]) => b - a);
        const topSorted = sorted.slice(0, 10); 
        const labels = topSorted.map(([name]) => name);
        // CRITICAL FIX: Force Number() to ensure data is numeric for Chart.js
        const scores = topSorted.map(([,score]) => Number(score) || 0); 
        
        // Create Bar Chart
        new Chart(barCanvas.getContext('2d'), {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Sentiment Score',
                    data: scores,
                    categoryPercentage: 0.8,
                    barPercentage: 0.9,
                    backgroundColor: scores.map(s => 
                        s >= 7.0 ? 'rgba(16, 185, 129, 0.8)' : 
                        s >= 4.0 ? 'rgba(245, 158, 11, 0.8)' : 
                        'rgba(239, 68, 68, 0.8)'
                    ),
                    borderColor: scores.map(s => 
                        s >= 7.0 ? '#10B981' : s >= 4.0 ? '#F59E0B' : '#EF4444'
                    ),
                    borderWidth: 2,
                    borderRadius: 6 // Slightly reduced border radius to prevent rendering glitches on small bars
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: {
                    duration: 500 // Faster animation to ensure they appear quickly
                },
                scales: {
                    y: {
                        beginAtZero: true,
                        max: 10,
                        ticks: { color: '#9CA3AF', font: { size: 11 } },
                        grid: { color: '#1F2937' }
                    },
                    x: {
                        ticks: { 
                            color: '#F9FAFB',
                            font: { size: 11 },
                            maxRotation: 45,
                            minRotation: 45,
                            autoSkip: false // Ensure all labels are shown
                        },
                        grid: { display: false }
                    }
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function(context) {
                                return `Score: ${context.raw}/10`;
                            }
                        }
                    }
                }
            }
        });
        
        // Create Doughnut Chart
        new Chart(doughnutCanvas.getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: ['Positive', 'Negative', 'Neutral'],
                datasets: [{
                    data: [dataStore.totalPositive, dataStore.totalNegative, dataStore.totalNeutral],
                    backgroundColor: ['rgba(16, 185, 129, 0.8)', 'rgba(239, 68, 68, 0.8)', 'rgba(245, 158, 11, 0.8)'],
                    borderColor: '#151B3D',
                    borderWidth: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '70%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: { color: '#F9FAFB', padding: 15, font: { size: 12 } }
                    }
                }
            }
        });
    }

    // Update Reviews Feed
    function updateReviewsFeed() {
        if (dataStore.recentReviews.length === 0) {
            reviewsFeed.innerHTML = '<div class="empty-state">No reviews yet. Submit the first one!</div>';
            return;
        }
        
        dataStore.recentReviews.sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));

        reviewsFeed.innerHTML = dataStore.recentReviews.map(r => `
            <div class="review-item">
                <div class="review-header">
                    <span class="review-company">${escapeHtml(r.company)}</span>
                    <span class="review-sentiment sentiment-${r.sentiment}">
                        ${r.sentiment.toUpperCase()} (${Number(r.score).toFixed(1)}/10)
                    </span>
                </div>
                <div class="review-body">${escapeHtml(r.review)}</div>
                <div style="font-size: 0.75rem; color: var(--text-secondary); margin-top: 0.5rem;">
                    ${new Date(r.timestamp).toLocaleString()}
                </div>
            </div>
        `).join('');
    }

    // Load initial data from server
    async function loadInitialData() {
        try {
            const statsRes = await fetch('/stats');
            if (!statsRes.ok) throw new Error('Stats API failed');
            const stats = await statsRes.json();
            
            if (stats.sentiment_distribution) {
                dataStore.totalPositive = stats.sentiment_distribution.positive || 0;
                dataStore.totalNegative = stats.sentiment_distribution.negative || 0;
                dataStore.totalNeutral = stats.sentiment_distribution.neutral || 0;
            }
            
            dataStore.companyScores = {};
            if (stats.company_rankings && Array.isArray(stats.company_rankings)) {
                stats.company_rankings.forEach(r => {
                    // Ensure we store numbers, not strings
                    dataStore.companyScores[r.company] = Number(r.score) || 0;
                });
            }

            const reviewsRes = await fetch('/reviews');
            if (!reviewsRes.ok) throw new Error('Reviews API failed');
            const reviewsData = await reviewsRes.json();
            
            if (Array.isArray(reviewsData)) {
                 dataStore.recentReviews = reviewsData.map(r => ({
                    company: r.company,
                    review: r.review,
                    sentiment: r.sentiment,
                    score: Number(r.score) || 0,
                    timestamp: r.timestamp
                }));
            }

            updateDashboard();
        } catch (error) {
            console.error("Error loading initial data:", error);
            showNotification('Failed to connect to server.', 'error');
        }
    }

    // Utilities
    function toggleLoading(loading) {
        submitBtn.disabled = loading;
        btnText.style.display = loading ? 'none' : 'block';
        btnLoader.style.display = loading ? 'block' : 'none';
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text || '';
        return div.innerHTML;
    }

    function showNotification(message, type) {
        const notif = document.createElement('div');
        notif.textContent = message;
        notif.style.cssText = `
            position: fixed;
            top: 100px;
            right: 20px;
            padding: 1rem 1.5rem;
            background: ${type === 'success' ? 'var(--success)' : 'var(--danger)'};
            color: white;
            border-radius: 8px;
            z-index: 1000;
            animation: slideIn 0.3s ease;
            box-shadow: 0 4px 12px rgba(0,0,0,0.3);
        `;
        document.body.appendChild(notif);
        setTimeout(() => notif.remove(), 3000);
    }
    
    loadInitialData();
});