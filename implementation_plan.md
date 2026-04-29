# Implementation Plan (Flask + MySQL, Modification Mode)

---

## 🧱 1. Approach

- Reuse existing Flask project
- Refactor, don’t rebuild
- Add missing logic instead of replacing everything

---

## 🗄️ 2. Database Updates

Modify existing tables:

Add fields (if missing):
- status (REGISTERED, TRIAGED, ATTENDED)
- priority_level (CRITICAL, NORMAL)
- queue_number
- room
- triaged_at
- attended_at

👉 If patient + visit are mixed, keep it for now but enforce status properly.

---

## 🔢 3. Queue Logic

- Assign queue_number ONLY during triage
- Unique per room per day
- Sort:
  ORDER BY priority DESC, triaged_at ASC

---

## ⚙️ 4. Flask Routes (Extend Existing)

### Registration
POST /register  
→ create patient  
→ status = REGISTERED  

---

### Triage
POST /triage/<patient_id>  
→ set:
  - priority
  - queue_number
  - room  
→ status = TRIAGED  

---

### Queue
GET /queue?room=X  
→ return TRIAGED patients only  
→ sorted by priority + time  

---

### Attend
POST /attend/<patient_id>  
→ status = ATTENDED  
→ set attended_at  

---

### Receipt
GET /receipt/<patient_id>  
→ return:
  - name
  - queue_number
  - room
  - priority  

---

## 🖥️ 5. Frontend (Vanilla JS)

- Update existing pages (DO NOT rebuild UI)

### /register
- form submit → POST /register

### /triage
- list REGISTERED patients
- assign priority + room

### /queue
- fetch sorted queue
- doctor marks attended

### receipt
- simple printable HTML

---

## 🔐 6. Critical Fixes

- Add validation:
  - cannot triage twice
  - cannot attend non-triaged patient
- Use transactions for queue number generation
- Enforce role-based access (simple middleware)

---

## 🚨 7. Biggest Risks (Fix These First)

1. Duplicate queue numbers  
2. Doctors seeing untriaged patients  
3. Manual queue manipulation  
4. Missing status tracking  

If these exist → your system fails in real life.

---

## 🎯 End State

- System enforces flow automatically
- Staff cannot “cheat” the process
- Queue reflects real urgency, not arrival order