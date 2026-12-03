const API_BASE_URL = window.location.origin.startsWith("http")
  ? window.location.origin
  : "http://127.0.0.1:8000";

const valTotalRequests = document.getElementById("val-total-requests");
const valAcquisitions = document.getElementById("val-acquisitions");
const valReleased = document.getElementById("val-released");
const valTimeouts = document.getElementById("val-timeouts");
const valTimeoutRate = document.getElementById("val-timeout-rate");
const valAvgWait = document.getElementById("val-avg-wait");
const valAvgHold = document.getElementById("val-avg-hold");

const imgChartWait = document.getElementById("img-chart-wait");
const imgChartTimeouts = document.getElementById("img-chart-timeouts");
const imgChartHold = document.getElementById("img-chart-hold");

const loadingState = document.getElementById("loading-state");
const errorState = document.getElementById("error-state");
const errorMessage = document.getElementById("error-message");
const analyticsContent = document.getElementById("analytics-content");
const lastUpdatedText = document.getElementById("last-updated-text");
const btnRefresh = document.getElementById("btn-refresh");
const btnRetry = document.getElementById("btn-retry");

function setLoading(isLoading) {
  if (isLoading) {
    loadingState.style.display = "block";
    errorState.style.display = "none";
    if (btnRefresh) btnRefresh.disabled = true;
  } else {
    loadingState.style.display = "none";
    if (btnRefresh) btnRefresh.disabled = false;
  }
}

function showError(messageText) {
  loadingState.style.display = "none";
  errorState.style.display = "block";
  errorMessage.textContent = messageText;
}

function updateMetricCards(data) {
  valTotalRequests.textContent = data.total_requests ?? 0;
  valAcquisitions.textContent = data.successful_acquisitions ?? 0;
  valReleased.textContent = data.released_locks ?? 0;
  valTimeouts.textContent = data.timed_out_requests ?? 0;

  const rate = data.timeout_rate_pct !== undefined ? Number(data.timeout_rate_pct).toFixed(1) : "0.0";
  valTimeoutRate.textContent = `${rate}%`;

  const avgWait = data.avg_wait_ms !== undefined ? Number(data.avg_wait_ms).toFixed(1) : "0.0";
  valAvgWait.textContent = `${avgWait} ms`;

  const avgHold = data.avg_hold_ms !== undefined ? Number(data.avg_hold_ms).toFixed(1) : "0.0";
  valAvgHold.textContent = `${avgHold} ms`;
}

function updateCharts() {
  const timestamp = Date.now();
  if (imgChartWait) {
    imgChartWait.src = `${API_BASE_URL}/analytics/charts/chart_wait_time.png?t=${timestamp}`;
  }
  if (imgChartTimeouts) {
    imgChartTimeouts.src = `${API_BASE_URL}/analytics/charts/chart_timeouts.png?t=${timestamp}`;
  }
  if (imgChartHold) {
    imgChartHold.src = `${API_BASE_URL}/analytics/charts/chart_hold_time.png?t=${timestamp}`;
  }
}

async function fetchAnalytics() {
  setLoading(true);

  try {
    const url = `${API_BASE_URL}/analytics/summary`;
    const response = await fetch(url);

    if (!response.ok) {
      throw new Error(`Server returned HTTP ${response.status}: ${response.statusText}`);
    }

    const data = await response.json();
    setLoading(false);
    updateMetricCards(data);
    updateCharts();

    const now = new Date();
    lastUpdatedText.textContent = `Updated at ${now.toLocaleTimeString()}`;
  } catch (err) {
    setLoading(false);
    showError(
      `Could not load analytics from ${API_BASE_URL}. Ensure the backend server is running (python3 -m uvicorn src.lock_adapter:app --port 8000). Details: ${err.message}`
    );
  }
}

if (btnRefresh) {
  btnRefresh.addEventListener("click", fetchAnalytics);
}

if (btnRetry) {
  btnRetry.addEventListener("click", fetchAnalytics);
}

window.addEventListener("DOMContentLoaded", fetchAnalytics);
