import os
import pandas as pd
from flask import Flask, render_template_string
import config

app = Flask(__name__)

API_BASE_URL = os.environ.get(
    "UW_API_BASE_URL",
    f"http://127.0.0.1:{getattr(config, 'API_PORT', 8000)}",
)


def get_live_profiles(limit: int = 25) -> dict:
    profiles = {}
    csv_path = getattr(config, "HOME_CREDIT_TEST_PATH", "")
    if csv_path and os.path.exists(csv_path):
        try:
            df = pd.read_csv(csv_path, nrows=limit)
            for idx, row in df.iterrows():
                aid = (
                    str(int(row["SK_ID_CURR"]))
                    if "SK_ID_CURR" in row and pd.notna(row["SK_ID_CURR"])
                    else f"ROW_{idx + 1}"
                )
                profiles[aid] = {
                    "applicant_id": aid,
                    "name": f"SK_{aid} — Live Dataset Record",
                    "consent_given": True,
                    "AMT_INCOME_TOTAL": float(row.get("AMT_INCOME_TOTAL") or 0.0),
                    "AMT_CREDIT": float(row.get("AMT_CREDIT") or 0.0),
                    "AMT_ANNUITY": float(row.get("AMT_ANNUITY") or 0.0),
                    "AMT_GOODS_PRICE": float(row.get("AMT_GOODS_PRICE") or 0.0),
                    "DAYS_EMPLOYED": float(row.get("DAYS_EMPLOYED") or 0.0),
                    "CNT_CHILDREN": int(float(row.get("CNT_CHILDREN") or 0)),
                    "CNT_FAM_MEMBERS": max(1, int(float(row.get("CNT_FAM_MEMBERS") or 1))),
                    "FLAG_OWN_CAR": str(row.get("FLAG_OWN_CAR") or "N"),
                    "FLAG_OWN_REALTY": str(row.get("FLAG_OWN_REALTY") or "N"),
                    "NAME_INCOME_TYPE": str(row.get("NAME_INCOME_TYPE") or "Working"),
                    "NAME_EDUCATION_TYPE": str(
                        row.get("NAME_EDUCATION_TYPE") or "Secondary / secondary special"
                    ),
                    "NAME_HOUSING_TYPE": str(row.get("NAME_HOUSING_TYPE") or "House / apartment"),
                }
        except Exception as exc:
            print("Warning loading live profiles from CSV:", exc)

    if not profiles:
        profiles["100001"] = {
            "applicant_id": "100001",
            "name": "SK_100001 — Default Profile",
            "consent_given": True,
            "AMT_INCOME_TOTAL": 135000.0,
            "AMT_CREDIT": 568800.0,
            "AMT_ANNUITY": 20560.5,
            "AMT_GOODS_PRICE": 450000.0,
            "DAYS_EMPLOYED": -2329,
            "CNT_CHILDREN": 0,
            "CNT_FAM_MEMBERS": 2,
            "FLAG_OWN_CAR": "N",
            "FLAG_OWN_REALTY": "Y",
            "NAME_INCOME_TYPE": "Working",
            "NAME_EDUCATION_TYPE": "Higher education",
            "NAME_HOUSING_TYPE": "House / apartment",
        }
    return profiles


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Home Credit · Underwriting Workstation</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<script src="https://cdn.tailwindcss.com"></script>
<script>
  tailwind.config = {
    theme: {
      extend: {
        fontFamily: {
          sans: ['Inter', 'system-ui', 'sans-serif'],
          mono: ['JetBrains Mono', 'ui-monospace', 'monospace']
        },
        colors: {
          surface: {
            50:  '#F8FAFC',
            100: '#F1F5F9',
            200: '#E2E8F0',
            300: '#CBD5E1',
            400: '#94A3B8',
            500: '#64748B',
            600: '#475569',
            700: '#334155',
            800: '#1E293B',
            900: '#0F172A',
            950: '#020617'
          },
          brand: {
            50:  '#EEF2FF',
            100: '#E0E7FF',
            200: '#C7D2FE',
            300: '#A5B4FC',
            400: '#818CF8',
            500: '#6366F1',
            600: '#4F46E5',
            700: '#4338CA',
            800: '#3730A3',
            900: '#312E81'
          },
          success: { DEFAULT: '#059669', soft: '#D1FAE5', text: '#065F46' },
          warning: { DEFAULT: '#D97706', soft: '#FEF3C7', text: '#92400E' },
          danger:  { DEFAULT: '#DC2626', soft: '#FEE2E2', text: '#991B1B' }
        },
        boxShadow: {
          'soft': '0 1px 2px 0 rgb(0 0 0 / 0.04), 0 1px 3px 0 rgb(0 0 0 / 0.06)',
          'card': '0 1px 3px 0 rgb(0 0 0 / 0.06), 0 4px 12px -2px rgb(0 0 0 / 0.06)',
          'elevated': '0 4px 6px -1px rgb(0 0 0 / 0.07), 0 10px 20px -4px rgb(0 0 0 / 0.08)'
        }
      }
    }
  }
</script>
<style>
  * { box-sizing: border-box; }
  body {
    background: #F8FAFC;
    color: #0F172A;
    -webkit-font-smoothing: antialiased;
  }
  .card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    box-shadow: 0 1px 3px 0 rgb(0 0 0 / 0.04), 0 1px 2px -1px rgb(0 0 0 / 0.04);
  }
  .field {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    color: #0F172A;
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
  }
  .field:focus {
    outline: none;
    border-color: #6366F1;
    box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.12);
  }
  .field::placeholder { color: #94A3B8; }
  .bar-track { background: #F1F5F9; }
  .spin { animation: spin 0.7s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .fade-in { animation: fadeIn 0.25s ease both; }
  @keyframes fadeIn {
    from { opacity: 0; transform: translateY(6px); }
    to   { opacity: 1; transform: none; }
  }
  .tab-active {
    background: #FFFFFF;
    color: #4F46E5;
    box-shadow: 0 1px 2px 0 rgb(0 0 0 / 0.05);
  }
  .tab-inactive {
    color: #64748B;
  }
  .tab-inactive:hover {
    color: #334155;
    background: rgba(255,255,255,0.6);
  }
  select.field {
    appearance: none;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 12 12'%3E%3Cpath fill='%2364748B' d='M3 4.5L6 7.5L9 4.5'/%3E%3C/svg%3E");
    background-repeat: no-repeat;
    background-position: right 10px center;
    padding-right: 28px;
  }
  input[type="checkbox"] {
    accent-color: #4F46E5;
  }
  .btn-primary {
    background: linear-gradient(180deg, #6366F1 0%, #4F46E5 100%);
    color: white;
    font-weight: 600;
    transition: opacity 0.15s ease, transform 0.1s ease;
  }
  .btn-primary:hover:not(:disabled) { opacity: 0.92; }
  .btn-primary:active:not(:disabled) { transform: scale(0.985); }
  .btn-primary:disabled { opacity: 0.55; cursor: not-allowed; }
  .section-label {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: #64748B;
  }
</style>
</head>
<body class="font-sans min-h-screen text-surface-900">

  <!-- ==================== LOGIN ==================== -->
  <div id="login-screen" class="min-h-screen flex items-center justify-center p-6 bg-surface-50">
    <div class="w-full max-w-[400px]">
      <div class="text-center mb-8">
        <div class="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-brand-600 text-white font-bold text-lg mb-4 shadow-card">
          HC
        </div>
        <h1 class="text-xl font-semibold tracking-tight text-surface-900">Underwriting Workstation</h1>
        <p class="text-sm text-surface-500 mt-1">Home Credit · Role-based access</p>
      </div>

      <div class="card rounded-2xl p-7">
        <div class="space-y-5">
          <div>
            <label class="section-label block mb-1.5">Quick role select</label>
            <select id="quick-role" onchange="fillDemoUser()" class="field w-full rounded-lg px-3 py-2.5 text-sm">
              <option value="officer">Loan Officer (officer)</option>
              <option value="underwriter">Senior Underwriter (underwriter)</option>
              <option value="admin">Risk Admin (admin)</option>
            </select>
          </div>

          <div>
            <label class="section-label block mb-1.5">Username</label>
            <input id="login-user" value="officer" class="field w-full rounded-lg px-3 py-2.5 text-sm" autocomplete="username">
          </div>

          <div>
            <label class="section-label block mb-1.5">Password</label>
            <input id="login-pass" type="password" value="officer123" class="field w-full rounded-lg px-3 py-2.5 text-sm" autocomplete="current-password">
          </div>

          <div id="login-error" class="hidden text-sm text-danger-text bg-danger-soft border border-red-200 rounded-lg px-3 py-2.5"></div>

          <button onclick="doLogin()" class="btn-primary w-full py-2.5 rounded-lg text-sm">
            Sign in
          </button>
        </div>
      </div>

      <p class="text-center text-xs text-surface-400 mt-6">
        Secured with JWT · XGBoost · Isolation Forest · SHAP
      </p>
    </div>
  </div>

  <!-- ==================== MAIN APP ==================== -->
  <div id="app-shell" class="hidden min-h-screen flex flex-col">

    <!-- Header -->
    <header class="bg-white border-b border-surface-200 sticky top-0 z-20">
      <div class="max-w-[1400px] mx-auto px-5 md:px-8 h-14 flex items-center justify-between gap-4">
        <div class="flex items-center gap-3 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-brand-600 flex items-center justify-center text-white text-xs font-bold shrink-0">HC</div>
          <div class="min-w-0 hidden sm:block">
            <p class="text-sm font-semibold text-surface-900 leading-tight truncate">Underwriting Workstation</p>
            <p class="text-[11px] text-surface-500 leading-tight">Home Credit · Agentic Risk Platform</p>
          </div>
        </div>

        <nav class="flex items-center gap-0.5 bg-surface-100 rounded-lg p-0.5">
          <button onclick="switchTab('underwrite')" id="tab-btn-underwrite"
            class="tab-btn tab-active px-3 py-1.5 rounded-md text-xs font-medium transition-all">
            Underwrite
          </button>
          <button onclick="switchTab('review')" id="tab-btn-review"
            class="tab-btn tab-inactive px-3 py-1.5 rounded-md text-xs font-medium transition-all">
            Review Queue
            <span id="queue-badge" class="ml-1 inline-flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-full bg-warning-soft text-warning-text text-[10px] font-semibold">0</span>
          </button>
          <button onclick="switchTab('batch')" id="tab-btn-batch"
            class="tab-btn tab-inactive px-3 py-1.5 rounded-md text-xs font-medium transition-all">
            Batch Scoring
          </button>
          <button onclick="switchTab('audit')" id="tab-btn-audit"
            class="tab-btn tab-inactive px-3 py-1.5 rounded-md text-xs font-medium transition-all">
            Audit & Fairness
          </button>
        </nav>

        <div class="flex items-center gap-3">
          <div class="text-right hidden md:block">
            <p id="user-display-name" class="text-xs font-semibold text-surface-800 leading-tight"></p>
            <p id="user-display-role" class="text-[11px] font-mono text-brand-600 leading-tight"></p>
          </div>
          <button onclick="doLogout()"
            class="text-xs font-medium text-surface-500 hover:text-danger border border-surface-200 hover:border-red-200 rounded-lg px-2.5 py-1.5 transition-colors">
            Logout
          </button>
        </div>
      </div>
    </header>

    <!-- Main Content -->
    <main class="flex-1 max-w-[1400px] w-full mx-auto px-5 md:px-8 py-6 md:py-8">

      <!-- ========== TAB 1: UNDERWRITE ========== -->
      <section id="tab-underwrite" class="grid grid-cols-1 xl:grid-cols-12 gap-6">
        <div class="xl:col-span-4">
          <div class="card rounded-xl p-5 space-y-5 sticky top-20">
            <div class="flex items-center justify-between gap-3">
              <label class="section-label">Applicant record</label>
              <label class="flex items-center gap-1.5 text-xs text-surface-600 cursor-pointer">
                <input type="checkbox" id="input-consent" checked class="w-3.5 h-3.5 rounded">
                Consent given
              </label>
            </div>
            <select id="applicant-select" onchange="loadApplicantData()" class="field w-full rounded-lg px-3 py-2.5 text-sm font-medium">
              {% for id, profile in profiles.items() %}
                <option value="{{ id }}">{{ profile.name }}</option>
              {% endfor %}
            </select>

            <div class="pt-4 border-t border-surface-100">
              <label class="section-label block mb-1.5">Lookup SK_ID_CURR via MCP</label>
              <div class="flex gap-2">
                <input id="input-id" class="field flex-1 rounded-lg px-3 py-2 text-sm font-mono" placeholder="e.g. 100001">
                <button onclick="fetchFromMcp()"
                  class="px-3 py-2 rounded-lg border border-surface-200 bg-surface-50 hover:bg-surface-100 text-xs font-medium text-brand-700 transition-colors whitespace-nowrap">
                  Fetch
                </button>
              </div>
              <p id="mcp-lookup-msg" class="text-[11px] text-surface-500 mt-1.5 min-h-[16px]"></p>
            </div>

            <div class="grid grid-cols-2 gap-3 pt-4 border-t border-surface-100">
              <div>
                <label class="section-label block mb-1">Annual Income</label>
                <input type="number" id="input-income" class="field w-full rounded-lg px-3 py-2 text-sm">
              </div>
              <div>
                <label class="section-label block mb-1">Credit Amount</label>
                <input type="number" id="input-credit" class="field w-full rounded-lg px-3 py-2 text-sm">
              </div>
              <div>
                <label class="section-label block mb-1">Loan Annuity</label>
                <input type="number" id="input-annuity" class="field w-full rounded-lg px-3 py-2 text-sm">
              </div>
              <div>
                <label class="section-label block mb-1">Goods Price</label>
                <input type="number" id="input-goods" class="field w-full rounded-lg px-3 py-2 text-sm">
              </div>
              <div>
                <label class="section-label block mb-1">Days Employed</label>
                <input type="number" id="input-days-employed" class="field w-full rounded-lg px-3 py-2 text-sm">
              </div>
              <div>
                <label class="section-label block mb-1">Income Type</label>
                <select id="input-income-type" class="field w-full rounded-lg px-3 py-2 text-sm">
                  <option>Working</option>
                  <option>Commercial associate</option>
                  <option>Pensioner</option>
                  <option>State servant</option>
                </select>
              </div>
              <div>
                <label class="section-label block mb-1">Education</label>
                <select id="input-education" class="field w-full rounded-lg px-3 py-2 text-sm">
                  <option>Higher education</option>
                  <option>Secondary / secondary special</option>
                  <option>Incomplete higher</option>
                  <option>Lower secondary</option>
                  <option>Academic degree</option>
                </select>
              </div>
              <div>
                <label class="section-label block mb-1">Housing</label>
                <select id="input-housing" class="field w-full rounded-lg px-3 py-2 text-sm">
                  <option>House / apartment</option>
                  <option>Rented apartment</option>
                  <option>With parents</option>
                  <option>Municipal apartment</option>
                </select>
              </div>
              <div>
                <label class="section-label block mb-1">Own Car / Realty</label>
                <div class="grid grid-cols-2 gap-2">
                  <select id="input-car" class="field rounded-lg px-2 py-2 text-sm">
                    <option value="N">Car: N</option>
                    <option value="Y">Car: Y</option>
                  </select>
                  <select id="input-realty" class="field rounded-lg px-2 py-2 text-sm">
                    <option value="Y">Realty: Y</option>
                    <option value="N">Realty: N</option>
                  </select>
                </div>
              </div>
              <div>
                <label class="section-label block mb-1">Children / Family</label>
                <div class="grid grid-cols-2 gap-2">
                  <input type="number" id="input-children" class="field rounded-lg px-2 py-2 text-sm" placeholder="Kids">
                  <input type="number" id="input-family" class="field rounded-lg px-2 py-2 text-sm" placeholder="Family">
                </div>
              </div>
            </div>

            <!-- Live Simulation & Recourse Parameters -->
            <div class="grid grid-cols-3 gap-2 pt-3 border-t border-surface-100">
              <div>
                <label class="section-label block mb-1">Target Score</label>
                <input type="number" step="1" id="param-target-score" value="60" class="field w-full rounded-lg px-2 py-1.5 text-xs font-mono">
              </div>
              <div>
                <label class="section-label block mb-1">Max FOIR</label>
                <input type="number" step="0.01" id="param-max-foir" value="0.55" class="field w-full rounded-lg px-2 py-1.5 text-xs font-mono">
              </div>
              <div>
                <label class="section-label block mb-1">Shock (bps)</label>
                <input type="number" step="25" id="param-rate-shock" value="200" class="field w-full rounded-lg px-2 py-1.5 text-xs font-mono">
              </div>
            </div>

            <div class="space-y-2 pt-1">
              <button onclick="runUnderwriting()" id="submit-btn"
                class="btn-primary w-full py-3 rounded-lg text-sm flex items-center justify-center gap-2">
                <span id="submit-label">Evaluate Application</span>
              </button>
              <div class="grid grid-cols-3 gap-2">
                <button onclick="runCounterfactuals()"
                  class="px-2.5 py-2 rounded-lg border border-surface-200 bg-surface-50 hover:bg-surface-100 text-xs font-medium text-surface-700 transition-colors">
                  Counterfactuals
                </button>
                <button onclick="runDebate()"
                  class="px-2.5 py-2 rounded-lg border border-surface-200 bg-surface-50 hover:bg-surface-100 text-xs font-medium text-brand-700 transition-colors">
                  Agent Debate
                </button>
                <button onclick="runRegSimulation()"
                  class="px-2.5 py-2 rounded-lg border border-surface-200 bg-surface-50 hover:bg-surface-100 text-xs font-medium text-surface-700 transition-colors">
                  RBI / DPDP
                </button>
              </div>
              <label class="flex items-center gap-2 text-[11px] text-surface-500 pt-1 cursor-pointer">
                <input type="checkbox" id="debate-use-llm" checked class="w-3.5 h-3.5 rounded">
                Use local Ollama for debate (uncheck for deterministic fallback)
              </label>
            </div>
          </div>
        </div>

        <div class="xl:col-span-8" id="output-decision">
          <div class="card rounded-xl p-12 text-center">
            <div class="w-12 h-12 rounded-full bg-surface-100 flex items-center justify-center mx-auto mb-4">
              <svg class="w-5 h-5 text-surface-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/>
              </svg>
            </div>
            <p class="text-sm text-surface-500">
              Select an applicant or fetch via MCP, then click <span class="font-medium text-surface-700">Evaluate Application</span>
            </p>
          </div>
        </div>
      </section>

      <!-- ========== TAB 2: REVIEW QUEUE ========== -->
      <section id="tab-review" class="hidden space-y-5">
        <div class="card rounded-xl p-5 flex flex-wrap justify-between items-center gap-4">
          <div>
            <h2 class="text-base font-semibold text-surface-900">Manual Review Queue</h2>
            <p class="text-sm text-surface-500 mt-0.5">Applications flagged for human review. Senior Underwriters and Risk Admins can issue overrides.</p>
          </div>
          <button onclick="loadReviewQueue()"
            class="px-3.5 py-2 rounded-lg border border-surface-200 bg-white hover:bg-surface-50 text-xs font-medium text-surface-700 transition-colors">
            Refresh
          </button>
        </div>
        <div id="review-queue-list" class="space-y-3"></div>
      </section>

      <!-- ========== TAB 3: BATCH SCORING ========== -->
      <section id="tab-batch" class="hidden">
        <div class="card rounded-xl p-6 space-y-5">
          <div class="flex flex-wrap justify-between items-start gap-4">
            <div>
              <h2 class="text-base font-semibold text-surface-900">Batch Portfolio Scoring</h2>
              <p class="text-sm text-surface-500 mt-0.5">
                Upload a Home Credit CSV (up to 50 MB) for vectorized XGBoost + Isolation Forest scoring.
              </p>
            </div>
            <div class="flex items-center gap-3">
              <input type="file" id="batch-file" accept=".csv"
                class="text-xs text-surface-500 file:mr-3 file:py-2 file:px-3.5 file:rounded-lg file:border-0 file:bg-brand-600 file:text-white file:text-xs file:font-semibold file:cursor-pointer hover:file:bg-brand-700">
              <button onclick="runBatchScoring()" id="batch-btn"
                class="btn-primary px-4 py-2 rounded-lg text-xs">
                Run Batch
              </button>
            </div>
          </div>
          <div id="batch-output"></div>
        </div>
      </section>

      <!-- ========== TAB 4: AUDIT & FAIRNESS ========== -->
      <section id="tab-audit" class="hidden space-y-5">
        <div class="grid grid-cols-1 md:grid-cols-2 gap-5">
          <div class="card rounded-xl p-5 space-y-4">
            <div>
              <h2 class="text-base font-semibold text-surface-900">Fairness & Bias Audit</h2>
              <p class="text-sm text-surface-500 mt-0.5">
                Demographic parity evaluation and drift remediation across application data. Restricted to Risk Admin.
              </p>
            </div>
            <div class="flex flex-wrap items-center gap-2">
              <input id="fairness-sample-rows" type="number" min="100" max="50000" value="5000" class="field rounded-lg px-2.5 py-1.5 text-xs w-28 font-mono" title="Sample rows">
              <input id="fairness-base-threshold" type="number" step="0.5" min="10" max="95" value="60" class="field rounded-lg px-2.5 py-1.5 text-xs w-24 font-mono" title="Base threshold">
              <button onclick="runFairnessAudit()" id="fairness-btn"
                class="btn-primary px-3.5 py-1.5 rounded-lg text-xs">
                Run Fairness Audit
              </button>
              <button onclick="runSelfCorrectFairness()" id="self-correct-btn"
                class="px-3.5 py-1.5 rounded-lg border border-surface-200 bg-surface-50 hover:bg-surface-100 text-xs font-medium text-brand-700 transition-colors">
                Self-Correct Fairness & Drift
              </button>
            </div>
            <pre id="fairness-output"
              class="text-xs font-mono bg-surface-50 border border-surface-200 rounded-lg p-4 overflow-x-auto text-surface-700 max-h-72 leading-relaxed">Click “Run Fairness Audit” to evaluate bias metrics.</pre>
          </div>

          <div class="card rounded-xl p-5 space-y-4">
            <div>
              <h2 class="text-base font-semibold text-surface-900">Model Governance</h2>
              <p class="text-sm text-surface-500 mt-0.5">
                Retrain XGBoost, Isolation Forest & SHAP artifacts and update HMAC signatures. Restricted to Risk Admin.
              </p>
            </div>
            <button onclick="triggerRetrain()" id="retrain-btn"
              class="px-4 py-2 rounded-lg text-xs font-semibold bg-warning text-white hover:opacity-90 transition-opacity">
              Retrain & Re-Sign Model
            </button>
            <pre id="retrain-output"
              class="text-xs font-mono bg-surface-50 border border-surface-200 rounded-lg p-4 overflow-x-auto text-surface-700 max-h-72 leading-relaxed">Model artifact status: Active & HMAC-verified.</pre>
          </div>
        </div>

        <!-- Natural Language Policy Engine -->
        <div class="card rounded-xl p-5 space-y-4">
          <div>
            <h2 class="text-base font-semibold text-surface-900">Natural Language Policy Engine</h2>
            <p class="text-sm text-surface-500 mt-0.5">
              Compile a plain-English underwriting rule into executable JSON and evaluate it side-by-side. Restricted to Senior Underwriter & Risk Admin.
            </p>
          </div>
          <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input id="nl-policy-name" value="High FOIR Low Score Rule" class="field rounded-lg px-3 py-2 text-xs" placeholder="Policy name">
            <input id="nl-policy-text" value="Reject if FOIR > 55% and credit score < 700, unless recent delinquencies == 0." class="field rounded-lg px-3 py-2 text-xs md:col-span-2" placeholder="Plain-English policy rule...">
          </div>
          <div class="flex flex-wrap items-center gap-2.5">
            <button onclick="compileNlPolicy()" id="nl-compile-btn" class="btn-primary px-4 py-2 rounded-lg text-xs">
              Compile Policy
            </button>
            <span class="text-xs text-surface-500 font-mono">Context:</span>
            <input id="nl-ctx-foir" type="number" step="0.01" value="0.62" class="field rounded-lg px-2.5 py-1.5 text-xs w-24" placeholder="FOIR">
            <input id="nl-ctx-score" type="number" step="0.1" value="54.0" class="field rounded-lg px-2.5 py-1.5 text-xs w-24" placeholder="Score">
            <input id="nl-ctx-delinq" type="number" step="1" value="1" class="field rounded-lg px-2.5 py-1.5 text-xs w-24" placeholder="Delinq">
            <button onclick="evaluateNlPolicy()"
              class="px-3.5 py-1.5 rounded-lg border border-surface-200 bg-white hover:bg-surface-50 text-xs font-medium text-surface-700 transition-colors">
              Evaluate
            </button>
          </div>
          <div id="nl-policy-output" class="grid grid-cols-1 md:grid-cols-2 gap-4"></div>
        </div>

        <!-- Audit Trail -->
        <div class="card rounded-xl p-5 space-y-4">
          <div class="flex justify-between items-center">
            <div>
              <h2 class="text-base font-semibold text-surface-900">Decision Audit Trail</h2>
              <p class="text-sm text-surface-500 mt-0.5">Immutable log of underwriting decisions and overrides.</p>
            </div>
            <button onclick="loadAuditHistory()"
              class="px-3.5 py-2 rounded-lg border border-surface-200 bg-white hover:bg-surface-50 text-xs font-medium text-surface-700 transition-colors">
              Refresh
            </button>
          </div>
          <div id="audit-table-wrap" class="overflow-x-auto"></div>
        </div>
      </section>

    </main>
  </div>

<script>
  const profiles = {{ profiles | tojson }};
  const API_BASE = {{ api_base_url | tojson }};
  let authToken = localStorage.getItem('uw_jwt') || '';
  let currentUser = JSON.parse(localStorage.getItem('uw_user') || 'null');
  let latestReceipt = null;
  let latestCompiledPolicy = null;

  function escapeHtml(val) {
    return String(val ?? '')
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  function setSelectIfOptionExists(selectId, value) {
    if (!value) return;
    const sel = document.getElementById(selectId);
    const hasOpt = Array.from(sel.options).some(o => o.value === String(value));
    if (hasOpt) sel.value = String(value);
  }

  function fillDemoUser() {
    const r = document.getElementById('quick-role').value;
    document.getElementById('login-user').value = r;
    document.getElementById('login-pass').value = r + '123';
  }

  function authHeaders(extra = {}) {
    return Object.assign({ 'Authorization': 'Bearer ' + authToken }, extra);
  }

  async function doLogin() {
    const username = document.getElementById('login-user').value.trim();
    const password = document.getElementById('login-pass').value;
    const errBox = document.getElementById('login-error');
    errBox.classList.add('hidden');

    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password })
      });
      const data = await res.json();
      if (!res.ok) {
        errBox.innerText = data.detail || 'Login failed';
        errBox.classList.remove('hidden');
        return;
      }
      authToken = data.access_token;
      currentUser = data;
      localStorage.setItem('uw_jwt', authToken);
      localStorage.setItem('uw_user', JSON.stringify(data));
      enterApp();
    } catch (e) {
      errBox.innerText = `Cannot reach FastAPI backend at ${API_BASE}`;
      errBox.classList.remove('hidden');
    }
  }

  function doLogout() {
    authToken = '';
    currentUser = null;
    localStorage.removeItem('uw_jwt');
    localStorage.removeItem('uw_user');
    document.getElementById('app-shell').classList.add('hidden');
    document.getElementById('login-screen').classList.remove('hidden');
  }

  function setButtonPerm(btnId, allowed) {
    const btn = document.getElementById(btnId);
    if (!btn) return;
    btn.disabled = !allowed;
    btn.classList.toggle('opacity-40', !allowed);
    btn.classList.toggle('cursor-not-allowed', !allowed);
  }

  function enterApp() {
    document.getElementById('login-screen').classList.add('hidden');
    document.getElementById('app-shell').classList.remove('hidden');
    document.getElementById('user-display-name').innerText = (currentUser && currentUser.full_name) || '';
    document.getElementById('user-display-role').innerText = (currentUser && currentUser.role) || '';

    const perms = new Set((currentUser && currentUser.permissions) || []);
    setButtonPerm('fairness-btn', perms.has('fairness_audit'));
    setButtonPerm('self-correct-btn', perms.has('fairness_audit'));
    setButtonPerm('retrain-btn', perms.has('retrain'));
    setButtonPerm('nl-compile-btn', perms.has('manage_policies'));

    loadApplicantData();
    loadReviewQueue();
  }

  function switchTab(name) {
    ['underwrite', 'review', 'batch', 'audit'].forEach(t => {
      document.getElementById('tab-' + t).classList.add('hidden');
      const btn = document.getElementById('tab-btn-' + t);
      btn.classList.remove('tab-active');
      btn.classList.add('tab-inactive');
    });
    document.getElementById('tab-' + name).classList.remove('hidden');
    const active = document.getElementById('tab-btn-' + name);
    active.classList.add('tab-active');
    active.classList.remove('tab-inactive');

    if (name === 'review') loadReviewQueue();
    if (name === 'audit') loadAuditHistory();
  }

  function collectApplicantPayload() {
    return {
      applicant_id: document.getElementById('input-id').value.trim(),
      consent_given: document.getElementById('input-consent').checked,
      AMT_INCOME_TOTAL: parseFloat(document.getElementById('input-income').value),
      AMT_CREDIT: parseFloat(document.getElementById('input-credit').value),
      AMT_ANNUITY: parseFloat(document.getElementById('input-annuity').value),
      AMT_GOODS_PRICE: parseFloat(document.getElementById('input-goods').value),
      DAYS_EMPLOYED: parseFloat(document.getElementById('input-days-employed').value),
      CNT_CHILDREN: parseFloat(document.getElementById('input-children').value || 0),
      CNT_FAM_MEMBERS: parseFloat(document.getElementById('input-family').value || 1),
      NAME_INCOME_TYPE: document.getElementById('input-income-type').value,
      NAME_EDUCATION_TYPE: document.getElementById('input-education').value,
      NAME_HOUSING_TYPE: document.getElementById('input-housing').value,
      FLAG_OWN_CAR: document.getElementById('input-car').value,
      FLAG_OWN_REALTY: document.getElementById('input-realty').value
    };
  }

  function loadApplicantData() {
    const sel = document.getElementById('applicant-select');
    const a = profiles[sel.value];
    if (!a) return;
    document.getElementById('input-id').value = a.applicant_id;
    document.getElementById('input-consent').checked = a.consent_given;
    document.getElementById('input-income').value = a.AMT_INCOME_TOTAL;
    document.getElementById('input-credit').value = a.AMT_CREDIT;
    document.getElementById('input-annuity').value = a.AMT_ANNUITY;
    document.getElementById('input-goods').value = a.AMT_GOODS_PRICE;
    document.getElementById('input-days-employed').value = a.DAYS_EMPLOYED;
    document.getElementById('input-children').value = a.CNT_CHILDREN;
    document.getElementById('input-family').value = a.CNT_FAM_MEMBERS;
    setSelectIfOptionExists('input-income-type', a.NAME_INCOME_TYPE);
    setSelectIfOptionExists('input-education', a.NAME_EDUCATION_TYPE);
    setSelectIfOptionExists('input-housing', a.NAME_HOUSING_TYPE);
    setSelectIfOptionExists('input-car', a.FLAG_OWN_CAR);
    setSelectIfOptionExists('input-realty', a.FLAG_OWN_REALTY);
  }

  async function fetchFromMcp() {
    const id = document.getElementById('input-id').value.trim();
    const msg = document.getElementById('mcp-lookup-msg');
    msg.innerText = 'Fetching from MCP server…';
    try {
      const res = await fetch(`${API_BASE}/api/v1/mcp-applicant/${encodeURIComponent(id)}`, { headers: authHeaders() });
      const data = await res.json();
      if (!res.ok || !data.result || !data.result.success) {
        msg.innerText = (data.result && data.result.message) || data.detail || 'Not found in dataset.';
        return;
      }
      const rec = data.result.applicant;
      if (rec.AMT_INCOME_TOTAL != null) document.getElementById('input-income').value = rec.AMT_INCOME_TOTAL;
      if (rec.AMT_CREDIT != null) document.getElementById('input-credit').value = rec.AMT_CREDIT;
      if (rec.AMT_ANNUITY != null) document.getElementById('input-annuity').value = rec.AMT_ANNUITY;
      if (rec.AMT_GOODS_PRICE != null) document.getElementById('input-goods').value = rec.AMT_GOODS_PRICE;
      if (rec.DAYS_EMPLOYED != null) document.getElementById('input-days-employed').value = rec.DAYS_EMPLOYED;
      if (rec.CNT_CHILDREN != null) document.getElementById('input-children').value = rec.CNT_CHILDREN;
      if (rec.CNT_FAM_MEMBERS != null) document.getElementById('input-family').value = rec.CNT_FAM_MEMBERS;
      setSelectIfOptionExists('input-income-type', rec.NAME_INCOME_TYPE);
      setSelectIfOptionExists('input-education', rec.NAME_EDUCATION_TYPE);
      setSelectIfOptionExists('input-housing', rec.NAME_HOUSING_TYPE);
      setSelectIfOptionExists('input-car', rec.FLAG_OWN_CAR);
      setSelectIfOptionExists('input-realty', rec.FLAG_OWN_REALTY);
      msg.innerText = `Loaded SK_ID_CURR ${id} via MCP.`;
    } catch (e) {
      msg.innerText = 'MCP lookup error: ' + e.message;
    }
  }

  function decisionBadge(decision) {
    const map = {
      APPROVED: 'bg-success-soft text-success-text border-green-200',
      CONDITIONAL_APPROVAL: 'bg-warning-soft text-warning-text border-amber-200',
      DECLINED: 'bg-danger-soft text-danger-text border-red-200',
      FLAGGED_FOR_MANUAL_REVIEW: 'bg-warning-soft text-warning-text border-amber-200',
      REJECTED_NON_COMPLIANT: 'bg-danger-soft text-danger-text border-red-200'
    };
    return map[decision] || 'bg-surface-100 text-surface-600 border-surface-200';
  }

  function gauge(score) {
    const num = Number(score) || 0;
    const c = num >= 60 ? '#059669' : (num >= 45 ? '#D97706' : '#DC2626');
    const deg = (Math.max(0, Math.min(100, num)) / 100) * 360;
    return `
      <div class="relative w-20 h-20 shrink-0">
        <div class="w-20 h-20 rounded-full" style="background: conic-gradient(${c} ${deg}deg, #F1F5F9 0deg);"></div>
        <div class="absolute inset-1.5 rounded-full bg-white flex flex-col items-center justify-center border border-surface-100">
          <span class="text-lg font-bold tracking-tight" style="color:${c}">${escapeHtml(num)}</span>
          <span class="text-[9px] text-surface-400 font-medium">/ 100</span>
        </div>
      </div>`;
  }

  function shapBars(drivers) {
    if (!drivers || !drivers.length) return `<p class="text-sm text-surface-500">No SHAP drivers available.</p>`;
    const maxAbs = Math.max(...drivers.map(d => Math.abs(Number(d.shap_value ?? d.impact ?? 0))), 0.0001);
    return drivers.map(d => {
      const val = Number(d.shap_value ?? d.impact ?? 0);
      const pct = Math.min(100, (Math.abs(val) / maxAbs) * 100);
      const color = val >= 0 ? '#DC2626' : '#059669';
      return `
        <div class="mb-3">
          <div class="flex justify-between text-xs mb-1">
            <span class="text-surface-700 font-medium">${escapeHtml(String(d.feature || '').replaceAll('_',' '))}</span>
            <span class="font-mono font-medium" style="color:${color}">${val > 0 ? '+' : ''}${val.toFixed(4)}</span>
          </div>
          <div class="bar-track h-1.5 rounded-full w-full overflow-hidden">
            <div class="h-full rounded-full transition-all" style="width:${pct}%; background:${color}"></div>
          </div>
        </div>`;
    }).join('');
  }

  async function runUnderwriting() {
    const btn = document.getElementById('submit-btn');
    const label = document.getElementById('submit-label');
    btn.disabled = true;
    label.innerHTML = '<span class="inline-block w-3.5 h-3.5 border-2 border-white/40 border-t-white rounded-full spin"></span> Evaluating…';

    const payload = collectApplicantPayload();
    const out = document.getElementById('output-decision');
    try {
      const res = await fetch(`${API_BASE}/api/v1/underwrite`, {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(payload)
      });
      const d = await res.json();
      if (!res.ok) {
        out.innerHTML = `<div class="card rounded-xl p-5 border-red-200 bg-danger-soft text-danger-text text-sm font-mono">${escapeHtml(d.detail || JSON.stringify(d))}</div>`;
        return;
      }
      latestReceipt = d.decision_receipt || null;
      loadReviewQueue();
      const badge = decisionBadge(d.decision);
      const selfCheck = d.self_check || { self_check_passed: true, issues: [] };
      const mcpStatus = (d.mcp && d.mcp.status) || 'UNKNOWN';

      out.innerHTML = `
        <div class="space-y-5 fade-in">
          <div class="card rounded-xl p-5 flex flex-wrap items-center justify-between gap-5">
            <div class="flex items-center gap-5">
              ${gauge(d.credit_risk_score)}
              <div>
                <div class="flex items-center gap-2 mb-1.5">
                  <span class="section-label">Decision Outcome</span>
                  <span class="text-[10px] font-mono px-2 py-0.5 rounded bg-surface-100 border border-surface-200 text-surface-500">MCP: ${escapeHtml(mcpStatus)}</span>
                </div>
                <span class="inline-flex items-center px-3 py-1 rounded-full text-sm font-semibold border ${badge}">${escapeHtml(String(d.decision || '').replaceAll('_',' '))}</span>
                <p class="text-sm text-surface-500 mt-2 max-w-md leading-relaxed">${escapeHtml(d.decision_reason)}</p>
              </div>
            </div>
            <div class="text-right">
              <p class="section-label">Risk Tier</p>
              <p class="text-sm font-semibold text-surface-800 mt-1">${escapeHtml(String(d.risk_tier || '').replaceAll('_',' '))}</p>
              <p class="text-xs text-surface-500 mt-2">PD: <span class="font-mono font-medium text-surface-700">${(Number(d.default_probability || 0)*100).toFixed(1)}%</span></p>
            </div>
          </div>

          <div class="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div class="card rounded-xl p-5">
              <p class="section-label mb-3">Fraud & Anomaly Signal</p>
              <p class="text-lg font-semibold ${d.fraud_assessment.fraud_risk_level === 'LOW' ? 'text-success' : 'text-danger'}">${escapeHtml(d.fraud_assessment.fraud_risk_level)}</p>
              <p class="text-xs text-surface-500 mt-1 font-mono">ML anomaly score: ${escapeHtml(d.fraud_assessment.ml_anomaly_score)}</p>
            </div>

            <div class="card rounded-xl p-5">
              <p class="section-label mb-3">Self-Check (Policy Review)</p>
              <p class="text-lg font-semibold ${selfCheck.self_check_passed ? 'text-success' : 'text-warning'}">${selfCheck.self_check_passed ? 'Passed' : 'Flagged'}</p>
              ${selfCheck.issues && selfCheck.issues.length
                ? `<ul class="text-sm text-surface-600 mt-2 space-y-1 list-disc list-inside">${selfCheck.issues.map(i => `<li>${escapeHtml(i)}</li>`).join('')}</ul>`
                : `<p class="text-sm text-surface-500 mt-1">All compliance & fairness checks passed.</p>`}
            </div>
          </div>

          <div class="card rounded-xl p-5">
            <p class="section-label mb-4">Top SHAP Drivers</p>
            ${shapBars(d.top_shap_drivers)}
          </div>

          <div class="card rounded-xl p-5">
            <p class="section-label mb-3">Generated Decision Explanation</p>
            <p class="text-sm font-mono text-surface-700 leading-relaxed whitespace-pre-line">${escapeHtml(d.explanation_letter)}</p>
          </div>

          <div class="card rounded-xl p-5 space-y-3">
            <div class="flex justify-between items-center">
              <p class="section-label">Verifiable Applicant Decision Receipt</p>
              <button onclick="verifyLatestReceipt()"
                class="px-3 py-1.5 rounded-lg border border-surface-200 bg-surface-50 hover:bg-surface-100 text-xs font-medium text-brand-700 transition-colors">
                Verify Signature
              </button>
            </div>
            <pre class="text-xs font-mono bg-surface-50 border border-surface-200 rounded-lg p-3 overflow-x-auto text-surface-700">${escapeHtml(JSON.stringify(latestReceipt, null, 2))}</pre>
            <p id="receipt-verify-status" class="text-xs font-mono text-surface-500"></p>
          </div>

          <div id="extra-insight-panel" class="space-y-4"></div>
        </div>`;
    } finally {
      btn.disabled = false;
      label.innerText = 'Evaluate Application';
    }
  }

  async function verifyLatestReceipt() {
    const statusEl = document.getElementById('receipt-verify-status');
    if (!latestReceipt) return;
    statusEl.innerText = 'Verifying HMAC signature…';
    const res = await fetch(`${API_BASE}/api/v1/receipt/verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ receipt: latestReceipt })
    });
    const data = await res.json();
    statusEl.innerText = data.valid
      ? `VALID receipt (${data.receipt_id}) — signature verified.`
      : `INVALID receipt: ${data.reason || 'verification failed'}`;
    statusEl.className = `text-xs font-mono ${data.valid ? 'text-success' : 'text-danger'}`;
  }

  async function runCounterfactuals() {
    const panel = document.getElementById('extra-insight-panel');
    if (!panel) {
      document.getElementById('output-decision').innerHTML = `<div class="card rounded-xl p-6 text-sm text-surface-500">Evaluate an application first, then click Counterfactuals.</div>`;
      return;
    }
    panel.innerHTML = `<div class="card rounded-xl p-5 text-sm text-surface-500">Computing constraint-aware counterfactuals…</div>`;

    const reqTargetScore = parseFloat(document.getElementById('param-target-score').value || 60);
    const reqMaxFoir = parseFloat(document.getElementById('param-max-foir').value || 0.55);

    const body = Object.assign({}, collectApplicantPayload(), {
      target_score: reqTargetScore,
      max_foir: reqMaxFoir
    });
    const res = await fetch(`${API_BASE}/api/v1/counterfactuals`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(body)
    });
    const data = await res.json();
    if (!res.ok) {
      panel.innerHTML = `<div class="card rounded-xl p-5 border-red-200 bg-danger-soft text-danger-text text-xs font-mono">${escapeHtml(data.detail || JSON.stringify(data))}</div>`;
      return;
    }

    const opts = data.recourse_options || [];
    const currentScore = data.current_score ?? '—';
    const targetScore = data.target_score ?? reqTargetScore;
    const maxFoirOut =
      data.max_foir ??
      (data.constraints && data.constraints.max_foir) ??
      reqMaxFoir;

    let emptyMsg = 'No recourse option met FOIR/anomaly/score bounds within retention limit.';
    if (data.status === 'ALREADY_ELIGIBLE') {
      emptyMsg = `Applicant already meets the target score (${currentScore} >= ${targetScore}); no score-raising recourse needed.`;
    }

    panel.innerHTML = `
      <div class="card rounded-xl p-5 space-y-3 fade-in">
        <div class="flex flex-wrap justify-between items-center gap-2">
          <p class="section-label">Constraint-Aware Counterfactual Recourse</p>
          <span class="text-xs font-mono text-brand-700">${escapeHtml(data.status || 'RESULT')} (Score ${escapeHtml(currentScore)} → Target ${escapeHtml(targetScore)} · Max FOIR ${escapeHtml(maxFoirOut)})</span>
        </div>
        ${opts.length ? opts.map(o => `
          <div class="bg-surface-50 border border-surface-200 rounded-lg p-3 text-xs space-y-1">
            <p class="font-semibold text-surface-900">#${escapeHtml(o.option_rank)} · Projected Score: <span class="text-success">${escapeHtml(o.projected_score)}</span> (+${escapeHtml(o.score_gain)})</p>
            <p class="text-surface-600">${escapeHtml(o.summary)}</p>
          </div>`).join('') : `<p class="text-xs text-surface-500">${escapeHtml(emptyMsg)}</p>`}
      </div>`;
  }

  async function runDebate() {
    const panel = document.getElementById('extra-insight-panel');
    if (!panel) {
      document.getElementById('output-decision').innerHTML = `<div class="card rounded-xl p-6 text-sm text-surface-500">Evaluate an application first, then click Agent Debate.</div>`;
      return;
    }
    panel.innerHTML = `<div class="card rounded-xl p-5 text-sm text-surface-500">Running adversarial multi-agent debate…</div>`;
    const payload = collectApplicantPayload();
    const res = await fetch(`${API_BASE}/api/v1/debate`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({
        applicant_id: payload.applicant_id,
        consent_given: payload.consent_given,
        applicant_data: payload,
        enable_llm: document.getElementById('debate-use-llm').checked
      })
    });
    const data = await res.json();
    if (!res.ok) {
      panel.innerHTML = `<div class="card rounded-xl p-5 border-red-200 bg-danger-soft text-danger-text text-xs font-mono">${escapeHtml(data.detail || JSON.stringify(data))}</div>`;
      return;
    }
    const d = data.debate || {};
    const appArg = d.approval_advocate || {};
    const riskArg = d.risk_advocate || {};
    const syn = d.synthesizer || {};
    panel.innerHTML = `
      <div class="card rounded-xl p-5 space-y-4 fade-in">
        <div class="flex justify-between items-center">
          <p class="section-label">Adversarial Multi-Agent Debate</p>
          <span class="text-[10px] font-mono px-2 py-0.5 rounded bg-surface-100 border border-surface-200 text-brand-700">Mode: ${escapeHtml(d.mode || 'unknown')}</span>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div class="bg-surface-50 border border-green-200 rounded-lg p-3 space-y-1.5">
            <p class="text-xs font-semibold text-success">Approval Advocate</p>
            <p class="text-xs text-surface-800">${escapeHtml(appArg.headline || '')}</p>
            <ul class="text-xs text-surface-600 list-disc list-inside">${(appArg.key_points || []).map(p => `<li>${escapeHtml(p)}</li>`).join('')}</ul>
          </div>
          <div class="bg-surface-50 border border-red-200 rounded-lg p-3 space-y-1.5">
            <p class="text-xs font-semibold text-danger">Risk Advocate</p>
            <p class="text-xs text-surface-800">${escapeHtml(riskArg.headline || '')}</p>
            <ul class="text-xs text-surface-600 list-disc list-inside">${(riskArg.key_points || []).map(p => `<li>${escapeHtml(p)}</li>`).join('')}</ul>
          </div>
        </div>
        <div class="bg-surface-50 border border-surface-200 rounded-lg p-3 space-y-1">
          <p class="text-xs font-semibold text-brand-700">Synthesizer (${escapeHtml(syn.recommended_stance || '')} · Confidence: ${escapeHtml(syn.confidence_level || '')})</p>
          <p class="text-xs text-surface-700">${escapeHtml(syn.reconciliation_summary || '')}</p>
        </div>
      </div>`;
  }

  async function runRegSimulation() {
    const panel = document.getElementById('extra-insight-panel');
    if (!panel) {
      document.getElementById('output-decision').innerHTML = `<div class="card rounded-xl p-6 text-sm text-surface-500">Evaluate an application first, then click RBI / DPDP.</div>`;
      return;
    }
    panel.innerHTML = `<div class="card rounded-xl p-5 text-sm text-surface-500">Running RBI & DPDP regulatory simulation…</div>`;
    const shockBps = parseInt(document.getElementById('param-rate-shock').value || '200', 10);
    const maxFoir = parseFloat(document.getElementById('param-max-foir').value || '0.55');
    const body = Object.assign({}, collectApplicantPayload(), {
      rate_shock_bps: shockBps,
      max_stressed_foir: Math.min(1.0, Math.max(maxFoir, 0.60))
    });
    const res = await fetch(`${API_BASE}/api/v1/regulatory-sim`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(body)
    });
    const data = await res.json();
    if (!res.ok) {
      panel.innerHTML = `<div class="card rounded-xl p-5 border-red-200 bg-danger-soft text-danger-text text-xs font-mono">${escapeHtml(data.detail || JSON.stringify(data))}</div>`;
      return;
    }
    const scenarios = data.scenarios || [];
    panel.innerHTML = `
      <div class="card rounded-xl p-5 space-y-3 fade-in">
        <div class="flex justify-between items-center">
          <p class="section-label">RBI & DPDP Regulatory Simulation (+${escapeHtml(shockBps)} bps)</p>
          <span class="text-xs font-mono font-semibold ${data.overall_compliant ? 'text-success' : 'text-warning'}">${escapeHtml(data.summary_status || '')}</span>
        </div>
        <div class="space-y-2">
          ${scenarios.map(s => `
            <div class="bg-surface-50 border border-surface-200 rounded-lg p-3 flex justify-between items-start gap-3 text-xs">
              <div>
                <p class="font-semibold text-surface-900">${escapeHtml(s.scenario)} <span class="text-surface-400 font-normal">(${escapeHtml(s.regulation)})</span></p>
                <p class="text-surface-600 mt-0.5">${escapeHtml(s.detail)}</p>
              </div>
              <span class="font-mono font-semibold shrink-0 ${s.passed ? 'text-success' : 'text-danger'}">${s.passed ? 'PASS' : 'FAIL'}</span>
            </div>`).join('')}
        </div>
      </div>`;
  }

  async function compileNlPolicy() {
    const out = document.getElementById('nl-policy-output');
    out.innerHTML = `<p class="text-xs text-surface-500 md:col-span-2">Compiling rule…</p>`;
    const res = await fetch(`${API_BASE}/api/v1/policies/compile`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({
        policy_name: document.getElementById('nl-policy-name').value.trim() || 'Custom Policy',
        policy_text: document.getElementById('nl-policy-text').value.trim()
      })
    });
    const data = await res.json();
    if (!res.ok) {
      out.innerHTML = `<p class="text-xs text-danger font-mono md:col-span-2">${escapeHtml(data.detail || JSON.stringify(data))}</p>`;
      return;
    }
    latestCompiledPolicy = data.compiled_rule;
    out.innerHTML = `
      <div class="bg-surface-50 border border-surface-200 rounded-lg p-3 space-y-1">
        <p class="section-label">Original English Policy</p>
        <p class="text-xs text-surface-800">${escapeHtml(data.original_text)}</p>
      </div>
      <div class="bg-surface-50 border border-surface-200 rounded-lg p-3 space-y-1">
        <p class="section-label text-brand-700">Compiled Executable Rule</p>
        <pre class="text-[11px] font-mono text-surface-700 overflow-x-auto">${escapeHtml(JSON.stringify(data.compiled_rule, null, 2))}</pre>
      </div>`;
  }

  async function evaluateNlPolicy() {
    const out = document.getElementById('nl-policy-output');
    if (!latestCompiledPolicy) {
      out.innerHTML = `<p class="text-xs text-warning md:col-span-2">Compile a policy first.</p>`;
      return;
    }
    const ctx = {
      foir: parseFloat(document.getElementById('nl-ctx-foir').value),
      credit_risk_score: parseFloat(document.getElementById('nl-ctx-score').value),
      recent_delinquencies: parseInt(document.getElementById('nl-ctx-delinq').value || '0', 10)
    };
    const res = await fetch(`${API_BASE}/api/v1/policies/evaluate`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ compiled_rule: latestCompiledPolicy, context: ctx })
    });
    const data = await res.json();
    const prev = out.innerHTML;
    out.innerHTML = prev + `
      <div class="bg-surface-50 border border-surface-200 rounded-lg p-3 md:col-span-2">
        <p class="section-label mb-1">Evaluation Result</p>
        <pre class="text-[11px] font-mono text-surface-700 overflow-x-auto">${escapeHtml(JSON.stringify(data, null, 2))}</pre>
      </div>`;
  }

  async function loadReviewQueue() {
    try {
      const res = await fetch(`${API_BASE}/api/v1/review-queue`, { headers: authHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      document.getElementById('queue-badge').innerText = data.count;
      const canOverride = ((currentUser && currentUser.permissions) || []).includes('override_review');
      const wrap = document.getElementById('review-queue-list');
      if (!data.items.length) {
        wrap.innerHTML = `
          <div class="card rounded-xl p-10 text-center">
            <p class="text-sm text-surface-500">No applications pending manual review.</p>
          </div>`;
        return;
      }
      wrap.innerHTML = data.items.map(item => `
        <div class="card rounded-xl p-4 flex flex-wrap justify-between items-center gap-4">
          <div class="space-y-1.5">
            <div class="flex items-center gap-2.5 flex-wrap">
              <span class="font-mono text-sm font-semibold text-surface-900">${escapeHtml(item.applicant_id)}</span>
              <span class="px-2.5 py-0.5 rounded-full text-xs font-medium border ${decisionBadge(item.decision)}">${escapeHtml(item.decision)}</span>
              <span class="text-xs text-surface-500">Score: <strong class="text-surface-800 font-mono">${escapeHtml(item.credit_risk_score)}</strong></span>
            </div>
            <p class="text-sm text-surface-500">${escapeHtml(item.decision_reason)}</p>
          </div>
          ${canOverride ? `
            <div class="flex items-center gap-2">
              <input id="note-${escapeHtml(item.applicant_id)}" placeholder="Audit note…" class="field rounded-lg px-3 py-1.5 text-xs w-52">
              <button onclick="submitOverride('${escapeHtml(item.applicant_id)}','APPROVED')"
                class="px-3 py-1.5 rounded-lg bg-success-soft text-success-text border border-green-200 text-xs font-semibold hover:bg-green-100 transition-colors">
                Approve
              </button>
              <button onclick="submitOverride('${escapeHtml(item.applicant_id)}','DECLINED')"
                class="px-3 py-1.5 rounded-lg bg-danger-soft text-danger-text border border-red-200 text-xs font-semibold hover:bg-red-100 transition-colors">
                Decline
              </button>
            </div>` : `
            <span class="text-[11px] text-warning font-medium">Senior Underwriter role required</span>`}
        </div>`).join('');
    } catch (_) {}
  }

  async function submitOverride(applicantId, decision) {
    const el = document.getElementById('note-' + applicantId);
    const notes = (el ? el.value.trim() : '') || 'Reviewed and verified by senior underwriter.';
    const res = await fetch(`${API_BASE}/api/v1/review-queue/${encodeURIComponent(applicantId)}/override`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ override_decision: decision, reviewer_notes: notes })
    });
    if (res.ok) {
      loadReviewQueue();
      loadAuditHistory();
    } else {
      const err = await res.json();
      alert(err.detail || 'Override failed');
    }
  }

  async function runBatchScoring() {
    const fileInput = document.getElementById('batch-file');
    const out = document.getElementById('batch-output');
    if (!fileInput.files.length) {
      out.innerHTML = `<p class="text-sm text-warning">Select a CSV file first.</p>`;
      return;
    }
    const formData = new FormData();
    formData.append('file', fileInput.files[0]);
    out.innerHTML = `<p class="text-sm text-surface-500">Scoring batch…</p>`;

    const res = await fetch(`${API_BASE}/api/v1/underwrite/batch`, {
      method: 'POST',
      headers: authHeaders(),
      body: formData
    });
    const data = await res.json();
    if (!res.ok) {
      out.innerHTML = `<p class="text-sm text-danger font-mono">${escapeHtml(data.detail)}</p>`;
      return;
    }
    const s = data.summary;
    out.innerHTML = `
      <div class="grid grid-cols-2 sm:grid-cols-5 gap-3 my-2">
        <div class="bg-surface-50 border border-surface-200 rounded-lg p-3">
          <p class="text-[10px] font-semibold text-surface-500 uppercase tracking-wider">Total</p>
          <p class="text-xl font-bold text-surface-900 mt-0.5">${s.total_processed}</p>
        </div>
        <div class="bg-success-soft border border-green-200 rounded-lg p-3">
          <p class="text-[10px] font-semibold text-success-text uppercase tracking-wider">Approved</p>
          <p class="text-xl font-bold text-success mt-0.5">${s.approved}</p>
        </div>
        <div class="bg-warning-soft border border-amber-200 rounded-lg p-3">
          <p class="text-[10px] font-semibold text-warning-text uppercase tracking-wider">Conditional</p>
          <p class="text-xl font-bold text-warning mt-0.5">${s.conditional}</p>
        </div>
        <div class="bg-warning-soft border border-amber-200 rounded-lg p-3">
          <p class="text-[10px] font-semibold text-warning-text uppercase tracking-wider">Manual Review</p>
          <p class="text-xl font-bold text-warning mt-0.5">${s.manual_review}</p>
        </div>
        <div class="bg-danger-soft border border-red-200 rounded-lg p-3">
          <p class="text-[10px] font-semibold text-danger-text uppercase tracking-wider">Declined</p>
          <p class="text-xl font-bold text-danger mt-0.5">${s.declined}</p>
        </div>
      </div>
      <div class="overflow-x-auto max-h-80 border border-surface-200 rounded-lg mt-4">
        <table class="w-full text-left text-sm">
          <thead class="bg-surface-50 text-surface-500 border-b border-surface-200">
            <tr>
              <th class="py-2.5 px-3 font-medium text-xs">Applicant ID</th>
              <th class="py-2.5 px-3 font-medium text-xs">Score</th>
              <th class="py-2.5 px-3 font-medium text-xs">Default Prob</th>
              <th class="py-2.5 px-3 font-medium text-xs">Anomaly</th>
              <th class="py-2.5 px-3 font-medium text-xs">Decision</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-surface-100">
            ${data.results.slice(0, 100).map(r => `
              <tr class="hover:bg-surface-50">
                <td class="py-2.5 px-3 font-mono text-xs">${escapeHtml(r.applicant_id)}</td>
                <td class="py-2.5 px-3 font-mono text-xs">${escapeHtml(r.credit_risk_score)}</td>
                <td class="py-2.5 px-3 font-mono text-xs">${(Number(r.default_probability || 0)*100).toFixed(1)}%</td>
                <td class="py-2.5 px-3 text-xs">${r.is_anomalous ? '<span class="text-danger font-medium">YES</span>' : 'NO'} <span class="text-surface-400">(${escapeHtml(r.anomaly_score)})</span></td>
                <td class="py-2.5 px-3"><span class="px-2 py-0.5 rounded-full text-[10px] font-medium border ${decisionBadge(r.decision)}">${escapeHtml(r.decision)}</span></td>
              </tr>`).join('')}
          </tbody>
        </table>
      </div>`;
  }

  async function runFairnessAudit() {
    const out = document.getElementById('fairness-output');
    const maxRows = parseInt(document.getElementById('fairness-sample-rows').value || '5000', 10);
    out.innerText = `Running fairness audit across ${maxRows} records…`;
    const res = await fetch(`${API_BASE}/api/v1/fairness-audit?max_rows=${maxRows}`, { headers: authHeaders() });
    const data = await res.json();
    out.innerText = JSON.stringify(data, null, 2);
  }

  async function runSelfCorrectFairness() {
    const out = document.getElementById('fairness-output');
    const sampleRows = parseInt(document.getElementById('fairness-sample-rows').value || '5000', 10);
    const baseThreshold = parseFloat(document.getElementById('fairness-base-threshold').value || '60');
    out.innerText = 'Running self-correcting fairness & PSI drift remediation…';
    const res = await fetch(`${API_BASE}/api/v1/admin/self-correct-fairness`, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify({ sample_rows: sampleRows, base_threshold: baseThreshold })
    });
    const data = await res.json();
    out.innerText = JSON.stringify(data, null, 2);
  }

  async function triggerRetrain() {
    const out = document.getElementById('retrain-output');
    out.innerText = 'Retraining XGBoost + Isolation Forest + SHAP…';
    const res = await fetch(`${API_BASE}/api/v1/admin/retrain`, { method: 'POST', headers: authHeaders() });
    const data = await res.json();
    out.innerText = res.ok ? (data.output || 'Retraining succeeded.') : (data.detail || 'Retrain failed.');
  }

  async function loadAuditHistory() {
    const res = await fetch(`${API_BASE}/api/v1/audit-history`, { headers: authHeaders() });
    if (!res.ok) return;
    const data = await res.json();
    const wrap = document.getElementById('audit-table-wrap');
    if (!data.items.length) {
      wrap.innerHTML = `<p class="text-sm text-surface-500 py-4">No decisions logged in this session yet.</p>`;
      return;
    }
    wrap.innerHTML = `
      <div class="overflow-x-auto border border-surface-200 rounded-lg">
        <table class="w-full text-left text-sm">
          <thead class="bg-surface-50 text-surface-500 border-b border-surface-200">
            <tr>
              <th class="py-2.5 px-3 font-medium text-xs">Timestamp</th>
              <th class="py-2.5 px-3 font-medium text-xs">Applicant</th>
              <th class="py-2.5 px-3 font-medium text-xs">Officer</th>
              <th class="py-2.5 px-3 font-medium text-xs">Score</th>
              <th class="py-2.5 px-3 font-medium text-xs">Decision</th>
              <th class="py-2.5 px-3 font-medium text-xs">Override By</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-surface-100">
            ${data.items.map(i => `
              <tr class="hover:bg-surface-50">
                <td class="py-2.5 px-3 font-mono text-xs text-surface-500">${escapeHtml(i.timestamp)}</td>
                <td class="py-2.5 px-3 font-mono text-xs">${escapeHtml(i.applicant_id)}</td>
                <td class="py-2.5 px-3 text-xs">${escapeHtml(i.submitted_by)}</td>
                <td class="py-2.5 px-3 font-mono text-xs">${escapeHtml(i.credit_risk_score)}</td>
                <td class="py-2.5 px-3"><span class="px-2 py-0.5 rounded-full text-[10px] font-medium border ${decisionBadge(i.decision)}">${escapeHtml(i.decision)}</span></td>
                <td class="py-2.5 px-3 font-mono text-xs text-brand-600">${escapeHtml(i.override_by || '—')}</td>
              </tr>`).join('')}
          </tbody>
        </table>
      </div>`;
  }

  window.onload = () => {
    if (authToken && currentUser) {
      enterApp();
    }
  };
</script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(
        HTML_TEMPLATE,
        profiles=get_live_profiles(),
        api_base_url=API_BASE_URL,
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)