# Emergency Admission & Queue Management System — Instructions

## 🎯 Objective
Build a production-grade Emergency Department (ED) system that handles:
- Patient registration
- Triage classification
- Queue prioritization
- Patient flow tracking
- Doctor treatment lifecycle

The system MUST reflect real-world ED behavior:
- Priority over fairness
- Real-time updates
- Zero ambiguity in patient state

---

## 👥 User Roles

### 1. Admin
- Full system control
- Create Users
- Manage users(edit user details, delete user, reset user password)
- View analytics and reports
- Search a particular patient
- Views a list of all patients - pagination added after 10 records; Can filter patients table list by 3 priority levels, The table is displayed in order of DESC timestamps ie the most recently registered patient appears at the top; The system updates in realtime after patient is registered
  
- View Individual patient's data - upon clicking a patient record on the patients table the user is redirected to the details of that specific patient
- Download the list of patients on screen as pdf depending on the page that the user is currently at

### 2. Receptionist
- Register patients
- Capture biodata
- Generate patient receipt in PDF AFTER triage
- Search a particular patient
- Views a list of all patients - pagination added after 10 records; Can filter patients table list by 3 priority levels, The table is displayed in order of DESC timestamps ie the most recently registered patient appears at the top; The system updates in realtime after patient is registered
  
- View Individual patient's data - upon clicking a patient record on the patients table the user is redirected to the details of that specific patient

### 3. Nurse
- Perform triage
- Assign:
  - Priority level (Critical, Urgent, Normal)
  - Queue number
  - Room assignment
- Add notes

### 4. Doctor
- View queue filtered by room
- Attend patients
- Verify patient receipt
- Update patient status → "ATTENDED"

---

## 🔁 Core Workflow (STRICT)

1. Receptionist registers patient
   → Status = `REGISTERED`

2. Nurse performs triage
   → Assign:
      - priority_level
      - queue_number
      - room
   → Status = `TRIAGED`

3. Receptionist generates receipt
   Receipt MUST include:
   - Patient Name
   - Queue Number
   - Assigned Room
   - Priority Level

4. Patient waits in assigned room queue

5. Doctor:
   - Views queue (sorted by priority + queue number)
   - Verifies receipt matches system
   - Attends patient

6. Doctor updates:
   → Status = `ATTENDED`

---

## 🚨 Rules You MUST NOT BREAK

- No patient skips triage
- Queue number is ONLY assigned by nurse
- Doctor cannot see un-triaged patients
- Receptionist cannot assign priority
- Queue must be dynamically ordered:
  - Critical > Urgent and Urgent > Normal
  - Then FIFO within same priority

---

## 🧠 Triage Logic (Simple Version)

Priority levels:
- CRITICAL → immediate
- URGENT → waiting on shorter queue
- NORMAL → waiting on longer queue

Instead of just labels, think:

CRITICAL → send directly to doctor (skip waiting area)
URGENT → short queue
NORMAL → long queue

Queue ordering:
ORDER BY:
1. priority_level (CRITICAL first, then URGENT then NORMAL)
2. triage_time ASC

---

## 🧾 Receipt Generation Rules

- Only generated AFTER triage
- Must reflect LIVE system data
- Used as verification token by doctor

---

## 🔐 Security Requirements

- Role-based access control (RBAC)
- Password hashing (bcrypt)
- No direct DB exposure
- Audit logs for:
  - triage
  - status updates


---

## ⚠️ Non-Negotiables

- No duplicate queue numbers per day per room
- Every patient must have a lifecycle:
  REGISTERED → TRIAGED → ATTENDED
- System must handle concurrent users
- No hardcoding

---

## 📊 Reporting

Admin should see:
- Total Patients in the System
- Total patients per day
- Average waiting time
- Number of critical cases
- Patients attended vs pending

---

## 🎯 Goal

This is NOT a CRUD app.

This is a **state machine controlling patient flow under pressure**.

Design like failure = hospital chaos.