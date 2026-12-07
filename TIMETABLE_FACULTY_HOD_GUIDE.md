# Chronos Academic — Faculty & HOD Guide: Timetable System

Welcome to **Chronos Academic**. This guide explains how Faculty and Heads of Department (HODs) use the **Timetable Agent**, **Unified Assistant**, **Timetables**, **Meetings**, and **Faculty Workload** views.

---

## 1. Signing In
- Open the application URL and enter the shared deployment access token (`APP_AUTH_TOKEN`) provided by your department administrator.
- Use the eye icon to verify your passphrase if needed.
- Your session remains active for 7 days via a secure browser cookie. Click **Sign Out** in the bottom-left sidebar when finished on a shared computer.

---

## 2. Two Ways to Work with Timetables

### Option A: Unified Assistant (`Auto` or `Timetable` mode)
1. Click **Unified Assistant** in the sidebar.
2. Keep the selector on **Auto** (or select **Timetable** explicitly).
3. Type natural-language requests such as:
   - *"Generate timetables for all three CSE Cyber Security batches."*
   - *"Show Mrs. Ruba’s complete faculty timetable across all semesters."*
   - *"Mrs. Shanthi is unavailable on Wednesday periods 3 and 4; reschedule cleanly."*
   - *"Find a common one-hour meeting slot for all department faculty on Wednesday."*
   - *"Check the active timetable for conflicts."*
4. Click **New Chat** anytime to start a fresh conversation. Navigating to another page and returning keeps your current transcript intact.

### Option B: Dedicated Timetable AI Workspace (`Timetable AI`)
1. Click **Timetable AI** in the sidebar for a split view with the live weekly grid on the right.
2. Use **Full timetable** (top-right of the grid) to expand the grid across the screen, and **Show assistant** to return to split view.
3. Click any class block in the grid to attach it as context for follow-up edits (e.g., *"Move that session to Friday"*).
4. Click **Generate All Sections** to run the OR-Tools CP-SAT solver directly across all active batches.

---

## 3. Inspecting Versions, Validating & Exporting (`Timetables`)
1. Open **Timetables** in the sidebar.
2. Switch between **Section**, **Faculty**, and **Room** views using the filter dropdowns.
3. Switch between saved versions (`v1 IMPORTED_BASELINE`, `v2`, `v3`, etc.):
   - `v1 (IMPORTED_BASELINE)` is preserved as the historical reference from imported college PDFs.
   - Freshly generated versions (`v2`, `v3`, ...) are independently validated (`Validated (0 conflicts)`).
4. Click **Check Clashes** to re-run deterministic validation, **Download Class (.xlsx)** for a single section, or **All Classes** for the complete college-format workbook.

---

## 4. HOD & Faculty Meetings (`Meetings`)
1. Open **Meetings** in the sidebar.
2. Enter a **Meeting Title**, choose **Attendees** (`All Department Faculty`, `HOD & Class Advisors`, or `Custom Selection`), optional **Room**, **Day**, and **Duration**.
3. Click **Search Common Slots** to find conflict-free clock-hour windows across all selected faculty.
4. Click **Schedule** on a matching slot to reserve the meeting.
5. If a scheduled meeting overlaps with the active timetable, a warning banner appears with a **Regenerate Timetable Around Meetings** button to solve a new conflict-free version.

---

## 5. Faculty Workload & Policies (`Faculty Workload`)
1. Open **Faculty Workload** in the sidebar to inspect each faculty member's:
   - **Allocated** vs **Declared** hours per week and **Remaining** weekly capacity (`hrs/wk`).
   - **Mon–Fri Distribution** (daily period counts).
   - **Consecutive Theory** status.
   - **Meetings** and **Responsibilities & External Commitments** (click **View full details** on any row to expand).
2. Click the edit icon on any row to adjust daily, weekly, or consecutive theory limits before regenerating.

---

## 6. Timetable Constraints & Validation Rules

Every generated timetable is solved by **Google OR-Tools CP-SAT** and checked by an **Independent Deterministic Validator** before saving.

### Hard Constraints (Always Enforced)
- **Zero clashes:** No faculty member, classroom, laboratory, or student section/subgroup (`Batch 1` / `Batch 2`) can be double-booked in the same period.
- **Laboratory blocks:** Practical/lab courses are scheduled as continuous multi-period blocks (such as 4-period labs) with appropriate lab room assignment.
- **Faculty workload limits:** Daily (`max_periods_per_day`) and weekly (`max_periods_per_week`) teaching limits are enforced across all batches.
- **Faculty & HOD meetings:** Scheduled meetings reserve the selected faculty and room so classes are not placed over them.
- **Custom constraints:** Faculty unavailability, subject day/period locks, and room unavailability rules added via **Constraints** or chat are enforced strictly.
- **Infeasibility protection:** If a request is mathematically impossible (for example, forcing 5 periods into 1 slot), the solver rejects it truthfully and keeps the previous valid timetable active.

### Soft Preferences (Optimized When Possible)
- **Consecutive theory limit:** Avoids excessive back-to-back theory classes for faculty (default max 2 consecutive theory periods).
- **Balanced daily distribution:** Spreads teaching hours evenly across Monday–Friday.
- **Minimum disruption:** When regenerating around meetings or repairs, preserves existing valid placements where possible.

