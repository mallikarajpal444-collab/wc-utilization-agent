# ================================
# WORK CENTRE UTILIZATION AGENT API
# ================================

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Optional

# ================================
# INIT APP
# ================================

app = FastAPI(title="Work Centre Utilization Agent API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ================================
# THRESHOLDS
# ================================

BOTTLENECK_UTIL      = 85.0   # utilization % — escalate (from spec §4.2)
OVERLOADED_UTIL      = 65.0   # utilization % — warn
UNDERUTILIZED_UTIL   = 50.0   # utilization % — underuse
LONG_RUNNER_DELAY    = 2.0    # delay hours — long runner flag
THROUGHPUT_WARN      = 20.0   # throughput deviation % — performance drop flag

# ================================
# SCHEMA
# ================================

class WorkCentreInput(BaseModel):
    work_centre:               str
    planned_hrs:               float
    actual_hrs:                float
    delay_hrs:                 float
    utilization_pct:           float
    throughput_deviation_pct:  float
    wc_status:                 str            # "active" | "idle"
    shift:                     Optional[str] = None

class BatchInput(BaseModel):
    work_centres: List[WorkCentreInput]

# ================================
# CORE LOGIC — single work centre
# ================================

def evaluate_work_centre(wc: WorkCentreInput) -> dict:

    issues     = []
    status     = "NORMAL"
    action     = "MONITOR"
    reason     = "Work centre is operating within normal parameters"
    insight    = "No issues detected"

    # ── IDLE CHECK ────────────────────────────────────────────
    if wc.wc_status.lower() == "idle":
        status  = "IDLE"
        action  = "INVESTIGATE"
        reason  = "Work centre is marked idle — verify if planned downtime or unplanned stoppage"
        insight = "Idle work centre detected"
        return _build_response(wc, status, issues, insight, action, reason)

    # ── ISSUE DETECTION ───────────────────────────────────────
    if wc.delay_hrs > LONG_RUNNER_DELAY:
        issues.append("LONG_RUNNER")

    if wc.utilization_pct > BOTTLENECK_UTIL:
        issues.append("HIGH_UTILIZATION")

    if wc.utilization_pct < UNDERUTILIZED_UTIL:
        issues.append("UNDERUTILIZED")

    if wc.throughput_deviation_pct > THROUGHPUT_WARN:
        issues.append("THROUGHPUT_DROP")

    # ── STATUS CLASSIFICATION ─────────────────────────────────
    if "HIGH_UTILIZATION" in issues and "LONG_RUNNER" in issues:
        status  = "BOTTLENECK"
        action  = "SHIFT_LOAD"
        reason  = "Work centre is overloaded and running behind schedule — redistribute jobs to relieve pressure"
        insight = f"Utilization at {wc.utilization_pct}% with {wc.delay_hrs}h delay — system choke point"

    elif "HIGH_UTILIZATION" in issues:
        status  = "OVERLOADED"
        action  = "SHIFT_LOAD"
        reason  = f"Utilization at {wc.utilization_pct}% — above escalation threshold ({BOTTLENECK_UTIL}%)"
        insight = "Work centre is overloaded but not yet causing delays — act before it becomes a bottleneck"

    elif "UNDERUTILIZED" in issues:
        status  = "UNDERUTILIZED"
        action  = "INCREASE_LOAD"
        reason  = f"Utilization at {wc.utilization_pct}% — below minimum threshold ({UNDERUTILIZED_UTIL}%)"
        insight = "Work centre has spare capacity — consider routing additional jobs here"

    elif "LONG_RUNNER" in issues:
        status  = "DELAYED"
        action  = "INVESTIGATE"
        reason  = f"Job is {wc.delay_hrs}h behind schedule — check for process inefficiency or resource issue"
        insight = "Running behind plan without overload — likely a process or setup issue"

    elif "THROUGHPUT_DROP" in issues:
        status  = "DEGRADED"
        action  = "INVESTIGATE"
        reason  = f"Throughput deviation at {wc.throughput_deviation_pct}% — performance below expected"
        insight = "Work centre is producing slower than its standard rate"

    elif wc.utilization_pct > OVERLOADED_UTIL:
        # warn zone: 65–85%
        status  = "WARN"
        action  = "MONITOR_CLOSELY"
        reason  = f"Utilization at {wc.utilization_pct}% — approaching overload threshold"
        insight = "Work centre in warning zone — monitor for further increase"

    return _build_response(wc, status, issues, insight, action, reason)


def _build_response(wc: WorkCentreInput, status: str, issues: list,
                    insight: str, action: str, reason: str) -> dict:
    return {
        "work_centre":              wc.work_centre,
        "shift":                    wc.shift,
        "planned_hrs":              wc.planned_hrs,
        "actual_hrs":               wc.actual_hrs,
        "delay_hrs":                wc.delay_hrs,
        "utilization_pct":          wc.utilization_pct,
        "throughput_deviation_pct": wc.throughput_deviation_pct,
        "wc_status":                wc.wc_status,
        "status":                   status,
        "issues":                   issues,
        "insight":                  insight,
        "recommendation": {
            "action": action,
            "reason": reason,
        },
    }

# ================================
# HEALTH CHECK
# ================================

@app.get("/")
def home():
    return {"status": "ok", "service": "Work Centre Utilization Agent API"}

# ================================
# SINGLE WORK CENTRE ENDPOINT
# ================================

@app.post("/evaluate")
def evaluate(wc: WorkCentreInput):
    return evaluate_work_centre(wc)

# ================================
# BATCH ENDPOINT — all work centres in one call
# ================================

@app.post("/evaluate/batch")
def evaluate_batch(data: BatchInput):
    results = [evaluate_work_centre(wc) for wc in data.work_centres]

    # summary counts for the n8n dashboard
    summary = {
        "total":         len(results),
        "bottlenecks":   sum(1 for r in results if r["status"] == "BOTTLENECK"),
        "overloaded":    sum(1 for r in results if r["status"] == "OVERLOADED"),
        "underutilized": sum(1 for r in results if r["status"] == "UNDERUTILIZED"),
        "delayed":       sum(1 for r in results if r["status"] == "DELAYED"),
        "normal":        sum(1 for r in results if r["status"] == "NORMAL"),
    }

    return {
        "summary":      summary,
        "work_centres": results,
    }
