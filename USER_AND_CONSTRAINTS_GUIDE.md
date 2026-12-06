# Chronos Academic — User & Constraints Reference Guide
**Velammal Engineering College — Department of CSE (Cyber Security)**  
**Academic Year:** 2026–2027 (Odd Semester) | **Timezone:** `Asia/Kolkata`

---

## 1. Accessing & Running the Application

- **Public Hosted URL (Cloudflare Tunnel):** https://tunes-strong-kilometers-cigarettes.trycloudflare.com
- **Local Startup:**
  ```bash
  ./start.sh
  ```
  - Backend + Built Frontend: `http://127.0.0.1:8008`
  - Vite Dev Server (optional): `http://127.0.0.1:5173` (proxies `/api` to `127.0.0.1:8008`)

---

## 2. How to Use the System (HOD & Faculty Guide)

The interface is organized into **4 pages** in the left sidebar:

### A. AI Assistant (Primary Workspace)
The AI Assistant is the main control center. You can type requests in plain English or click any of the example prompts.

- **Generate Full Department Timetables:**
  - *"Generate timetables for all three CSE Cyber Security batches."*
  - Generates clash-free schedules simultaneously across **Sem III (2025–2029)**, **Sem V (2024–2028)**, and **Sem VII (2023–2027)**.
- **Inspect a Faculty Member's Consolidated Schedule:**
  - *"Show Mrs. Ruba's complete faculty timetable across all semesters."*
- **Enforce Teaching & Fatigue Policies:**
  - *"Avoid consecutive theory classes for all faculty, but allow extended laboratory sessions."*
  - *"Limit Mrs. Pramila to at most 4 periods per day."*
- **Handle Faculty Leave / Unavailability:**
  - *"Dr. Abisha is unavailable on Monday morning; reschedule her classes."*
- **Find & Book HOD / Faculty Meetings:**
  - *"Find a common 1-hour meeting slot for all department faculty on Wednesday."*
  - Review the suggested clock-time slots, then confirm to schedule.
- **Modify a Specific Class:**
  - Click any session block in the timetable grid on the right to select it, then ask: *"Move this selected session to Friday afternoon"* or *"Avoid this slot."*
- **Check Reference Data Discrepancies:**
  - *"Show the discrepancies between the workload spreadsheet and timetable PDFs."*
- **Download Timetables:**
  - Click **Download Class (.xlsx)** (exports only the currently selected batch) or **All Classes** in the top-right bar, or ask *"Export Sem V timetable to Excel."*

### B. Timetables
- **View Modes:**
  - **Section-wise:** View Sem III, Sem V, or Sem VII individually (parallel Batch 1 / Batch 2 labs appear stacked in the same slot).
  - **Faculty-wise:** View any faculty member's consolidated timetable across all semesters **with their scheduled HOD/faculty meetings overlaid** in amber.
  - **Room-wise:** View classroom (`LH-II-CS`, `LH-III-CS`, `LH-IV-CS`) and lab (`CYBER-LAB-1`, `CYBER-LAB-2`) utilization.
- **Check Clashes:** Runs the independent deterministic validator (`0` hard violations required for `valid` status).
- **Download (.xlsx):** Exports in Velammal Engineering College **Form No. AC 04** format (landscape A4, AM/PM timings, vertical `BREAK`/`LUNCH`/`GAP` columns, Course & Faculty Legend, Class Advisor, and HOD/Principal signature blocks).
  - **Download Class (.xlsx):** Downloads only the currently selected class.
  - **Download All (.xlsx):** Downloads a multi-sheet workbook with all 3 batches.

### C. Meetings
- **Search Common Availability:**
  1. Enter a meeting title (e.g., *Department HOD & Faculty Meeting*).
  2. Select **Attendee Scope**: *All Department Faculty*, *HOD & Class Advisors*, or *Custom Selection*.
  3. Optionally pick a room (*No Classroom Needed* or a specific hall).
  4. Select day and duration (`45 min`, `60 min`, or `90 min`) and click **Search Common Slots**.
  5. Click any available slot to book the meeting.
- **Conflict Resolution:** If a scheduled meeting overlaps with an active timetable, a warning banner lists the conflicts and provides a **Regenerate Timetable Around Meetings** button to automatically shift affected classes.

### D. Faculty Workload
- View **Declared vs. Allocated** weekly hours, lab periods, remaining capacity, Monday–Friday daily load distribution, maximum consecutive theory runs, scheduled meetings, and external department commitments.
- Click the **pencil icon** next to any faculty member's limits (`max/day`, `max/week`, `max consecutive theory`) to update their policy inline.

---

## 3. Scheduling Constraints & Policies Currently Implemented

### 3.1 Institutional Timing & Grid Structure
- **Working Days:** Monday to Friday (`5` days/week).
- **Daily Periods & Timings:**
  - **Sem III & Sem V:** `8` periods/day (`08:40–16:00`).
  - **Sem VII:** `10` periods/day (`08:40–17:30`, with P9–P10 for Add-on/Skill courses).
  - **Breaks:** Short Break after P2 (`10:20–10:30`), Lunch after P4 (`12:10–12:50`), Short Break after P6 (`14:20–14:30`), Gap after P8 (`16:00–16:10`).

### 3.2 Hard Constraints (Strictly Enforced by Solver & Validator)
A timetable is rejected (`INFEASIBLE` or `invalid`) if any of the following are violated:

1. **No Faculty Double-Booking:** A faculty member cannot teach two sessions at the same `(day, period)` across all three batches (Sem III, V, VII).
2. **No Section / Subgroup Clash:**
   - Full-class (`ALL`) sessions cannot overlap with any other session for that section.
   - Parallel subgroup sessions (`Batch 1` and `Batch 2`) **can** run simultaneously in the same `(day, period)` for the same section (e.g., Sem III parallel labs), but neither subgroup can overlap with itself or an `ALL` session.
3. **No Room Double-Booking:** Two sessions cannot use the same room at the same `(day, period)`.
4. **Room Type, Compatibility & Capacity:**
   - Theory/activity subjects must be placed in `classroom` rooms with `capacity >= student_count`.
   - Laboratory subjects must be placed in `laboratory` rooms explicitly marked compatible with that lab subject and with `capacity >= student_count / 2` (for split batches) or `student_count` (for full-class labs).
5. **Faculty Eligibility:** A session can only be taught by a faculty member registered as eligible for that subject.
6. **Faculty Availability & Restricted Timings:** Sessions cannot be placed in periods outside `faculty.availability` or inside `faculty.restricted_timings`.
7. **Lunch & Gap Boundary Protection:** Multi-period blocks (such as 4-period labs or 4-period MOOC/Placement blocks) cannot cross the **Lunch** boundary (between P4 and P5), the **Gap** boundary (between P8 and P9), or exceed the section's `periods_per_day`. *(Short breaks after P2 and P6 may be spanned by 4-period blocks, matching the reference college timetables.)*
8. **Lab Duration Requirement:** Laboratory sessions must have `duration >= 2` (4 periods in the current dataset).
9. **Faculty Daily & Weekly Workload Limits:** Total allocated periods per day and per week for each faculty member must not exceed `max_periods_per_day` (default `5`) and `max_periods_per_week` (default `20`), unless overridden by an active constraint.
10. **Maximum Consecutive Theory Limit (`max_consecutive_theory`):** Across all batches combined, a faculty member cannot teach more than `max_consecutive_theory` (default `2`) consecutive academic theory periods on a day. *Laboratory sessions and non-academic activities (e.g., Placement/Library) are excluded from this consecutive-theory limit.*
11. **Mandatory Meetings Blocking:** All `scheduled` meetings block their `required_attendee_ids` and `room_id` (if assigned) from teaching allocations during those periods.
12. **Required Weekly Teaching Hours:** Every active `TeachingAssignment` must receive its exact required `periods_per_week` and `num_sessions`.

### 3.3 Custom User & Agent Constraints (`SUPPORTED_CONSTRAINT_TYPES`)
Users or the AI Assistant can add persistent or one-off constraints (marked `hard` or `soft`):

| Constraint Type | Purpose |
| :--- | :--- |
| `avoid_subject_slot` | Block or penalize a subject (or section+subject) on a specific day/periods |
| `pin_subject_day` | Force or prefer a subject to run on a specific day (and optional periods) |
| `distribute_subject` | Prevent multiple sessions of the same subject on the same day (hard or soft) |
| `faculty_unavailable` | Block a faculty member on a specific day/periods (supports recurring or one-time `date_str`) |
| `room_unavailable` | Block a room on a specific day/periods |
| `lock_day` | Lock all existing allocations on a given day (optionally for a specific section) |
| `lock_labs` | Lock all existing laboratory sessions in place during re-optimization |
| `lock_session` | Lock a specific `(section, subject, day)` session |
| `lock_activity` | Lock placement/activity blocks in place during re-optimization |
| `max_consecutive_theory` | Override consecutive theory period limit globally or for a specific faculty |
| `max_periods_per_day` | Override daily teaching period limit globally or for a specific faculty |

### 3.4 Soft Optimization Objectives (Weighted Minimization)
When multiple valid schedules exist, the OR-Tools CP-SAT solver minimizes the weighted sum of:
- **Preserve Existing Allocations (`weight = 45`):** Minimizes disruption when modifying or regenerating an existing timetable.
- **Soft `distribute_subject` (`weight = 35` requested / `15` default):** Spreads a subject's weekly sessions across different days.
- **Soft Custom Preferences (`weight = 25`):** Respects soft `avoid_subject_slot` and `pin_subject_day` requests.
- **Avoid Same-Subject Consecutive Theory (`weight = 20`):** Discourages back-to-back theory periods of the same subject for a section.
- **Avoid Faculty Consecutive Theory (`weight = 18`):** Softly discourages consecutive theory periods for faculty even within their hard limit.
- **Faculty Preferred Timings (`weight = 12`):** Penalizes placing sessions outside a faculty member's `preferred_timings`.
- **Balance Faculty Daily Peak Load (`weight = 10`):** Minimizes each faculty member's busiest day of the week.
